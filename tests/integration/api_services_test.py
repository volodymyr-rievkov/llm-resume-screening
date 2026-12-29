"""HTTP routes with the real services, SQLite and runner and scripted LLM clients; SPEC sections 10 and 13."""

import asyncio
import csv
import io
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pytest_mock import MockerFixture

from llm_resume_screening.api.app import create_app, utc_now
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category
from llm_resume_screening.llm.client import LlmError, LlmProviderError, LlmRateLimitError, LlmRequest
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.requirements_extractor import EXTRACTION_SCHEMA_NAME
from llm_resume_screening.services.resume_evaluator import RATINGS_SCHEMA_NAME
from tests.integration.conftest import Clock
from tests.shared.constants import EXTRACTION_FAILED_MESSAGE
from tests.shared.factories.files import compact_docx_bytes
from tests.shared.fake_llm import FakeLlmClient, GatedLlmClient
from tests.shared.llm_responses import extraction_json, ratings_json, schema_ids

WAIT_SECONDS = 10
PROBE_SECONDS = 0.1  # how long a request that must stay blocked is watched
VACANCY = "Потрібен Python розробник. Знання Django є обов'язковим. Досвід з Docker буде перевагою."
DJANGO_QUOTE = "Знання Django є обов'язковим"
PYTHON_QUOTE = "Потрібен Python розробник"
DOCKER_QUOTE = "Досвід з Docker"
RESUME_A = "Python розробник з п'ятирічним досвідом. Створив кілька проєктів на Django та підтримував їх."
RESUME_B = "Junior Python розробник, пише невеликі скрипти для автоматизації та вивчає основи вебу."
EXTRACTION = extraction_json(
    (Category.CRITICAL.value, "Django knowledge", DJANGO_QUOTE),
    (Category.MUST_HAVE.value, "Python", PYTHON_QUOTE),
    (Category.NICE_TO_HAVE.value, "Docker", DOCKER_QUOTE),
)
# Nice-to-have is excluded below, so the evaluation sends R1 (critical) and R2 (must have).
RATINGS_A = ratings_json(
    ("R1", 2, "Built Django projects", "Створив кілька проєктів на Django"), ("R2", 2, "Python", "Python розробник")
)
RATINGS_B = ratings_json(("R1", 1, "Some web basics", "вивчає основи вебу"), ("R2", 0, "No evidence", None))

RATINGS_B_ALL = ratings_json(
    ("R1", 1, "Some web basics", "вивчає основи вебу"), ("R2", 0, "No evidence", None), ("R3", 0, "No evidence", None)
)
RATINGS_A_ALL = ratings_json(
    ("R1", 2, "Built Django projects", "Створив кілька проєктів на Django"),
    ("R2", 2, "Python", "Python розробник"),
    ("R3", 0, "No evidence", None),
)


@asynccontextmanager
async def _serve_app(
    settings: Settings,
    extraction_client: FakeLlmClient,
    evaluation_client: FakeLlmClient,
    now: Clock | None = None,
) -> AsyncIterator[tuple[httpx.AsyncClient, FastAPI]]:
    app = create_app(
        settings, extraction_client=extraction_client, evaluation_client=evaluation_client, now=now or utc_now
    )
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http, app


@asynccontextmanager
async def _serve(
    settings: Settings,
    extraction_client: FakeLlmClient,
    evaluation_client: FakeLlmClient,
    now: Clock | None = None,
) -> AsyncIterator[tuple[httpx.AsyncClient, EvaluationRunner]]:
    async with _serve_app(settings, extraction_client, evaluation_client, now) as (http, app):
        yield http, app.state.runner


async def _post_resume(http: httpx.AsyncClient, base: str, filename: str, text: str) -> httpx.Response:
    return await http.post(f"{base}/resumes", json={"filename": filename, "text": text})


async def test_full_flow_from_vacancy_to_ranked_results_and_csv(api_settings: Settings) -> None:
    extraction_client = FakeLlmClient([EXTRACTION])
    evaluation_client = FakeLlmClient([RATINGS_A, RATINGS_B])

    async with _serve(api_settings, extraction_client, evaluation_client) as (http, runner):
        session_id = (await http.post("/api/sessions")).json()["session_id"]
        base = f"/api/sessions/{session_id}"

        assert (await http.put(f"{base}/vacancy", json={"text": VACANCY})).status_code == 200
        assert (await http.patch(f"{base}/vacancy", json={"name": " Backend "})).json() == {"name": "Backend"}
        assert (await http.get(f"{base}/vacancy")).json() == {"name": "Backend", "text": VACANCY}
        extracted = (await http.post(f"{base}/requirements/extract")).json()
        assert [item["category"] for item in extracted["items"]] == ["critical", "must_have", "nice_to_have"]
        critical_id, must_have_id, nice_id = (item["id"] for item in extracted["items"])

        edited = await http.patch(f"{base}/requirements/{must_have_id}", json={"text": "Python experience"})
        assert [item["text"] for item in edited.json()["items"]][1] == "Python experience"
        assert [item["source"] for item in edited.json()["items"]] == ["llm", "manual", "llm"]
        removed = await http.delete(f"{base}/requirements/{nice_id}")
        assert [item["id"] for item in removed.json()["items"]] == [critical_id, must_have_id]

        first = await _post_resume(http, base, "a.txt", RESUME_A)
        second = await _post_resume(http, base, "b.txt", RESUME_B)
        duplicate = await _post_resume(http, base, "a-copy.txt", RESUME_A)
        assert (first.status_code, second.status_code, duplicate.status_code) == (201, 201, 200)
        assert duplicate.json() == {"resume": first.json()["resume"], "duplicate": True}
        assert (await http.get(f"{base}")).json()["resume_count"] == 2

        assert (await http.post(f"{base}/evaluation")).status_code == 202
        await asyncio.wait_for(runner.wait(session_id), WAIT_SECONDS)
        status = (await http.get(f"{base}/evaluation")).json()
        assert status == {"running": False, "pending": 0, "processing": 0, "done": 2, "failed": 0}

        results = (await http.get(f"{base}/results")).json()
        assert {c["model"] for c in results["evaluated"]} == {evaluation_client.model}
        assert [(c["rank"], c["filename"], c["group"]) for c in results["evaluated"]] == [
            (1, "a.txt", "all_critical_met"),
            (2, "b.txt", "critical_partly_met"),
        ]
        assert results["not_evaluated"] == []
        assert [r["requirement_id"] for r in results["evaluated"][0]["ratings"]] == [critical_id, must_have_id]

        csv_response = await http.get(f"{base}/results.csv")
        assert csv_response.headers["content-disposition"] == 'attachment; filename="results.csv"'
        rows = list(csv.reader(io.StringIO(csv_response.content.decode("utf-8-sig"))))
        assert [(row[0], row[1], row[6], row[8]) for row in rows[1:]] == [
            ("1", "a.txt", "critical", "2"),
            ("1", "a.txt", "must_have", "2"),
            ("2", "b.txt", "critical", "1"),
            ("2", "b.txt", "must_have", "0"),
        ]

    assert {r.schema_name for r in extraction_client.requests} == {EXTRACTION_SCHEMA_NAME}
    assert [r.schema_name for r in evaluation_client.requests] == [RATINGS_SCHEMA_NAME] * 2
    assert VACANCY in extraction_client.requests[0].user
    assert RESUME_A in evaluation_client.requests[0].user
    assert RESUME_B in evaluation_client.requests[1].user


async def _drop_last_and_evaluate(http: httpx.AsyncClient, runner: EvaluationRunner, base: str) -> None:
    extracted = (await http.get(f"{base}/requirements")).json()["items"]
    await http.delete(f"{base}/requirements/{extracted[2]['id']}")
    await _evaluate(http, runner, base)


async def _evaluate(http: httpx.AsyncClient, runner: EvaluationRunner, base: str) -> None:
    assert (await http.post(f"{base}/evaluation")).status_code == 202
    await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)


async def test_reextraction_resets_scores_and_vacancy_resave_is_noop(api_settings: Settings) -> None:
    extraction_client = FakeLlmClient([EXTRACTION, EXTRACTION])
    evaluation_client = FakeLlmClient([RATINGS_A, RATINGS_B, RATINGS_A, RATINGS_B])

    async with _serve(api_settings, extraction_client, evaluation_client) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _post_resume(http, base, "b.txt", RESUME_B)
        await _drop_last_and_evaluate(http, runner, base)
        assert len((await http.get(f"{base}/results")).json()["evaluated"]) == 2
        stored = (await http.get(f"{base}/requirements")).json()

        same = await http.put(f"{base}/vacancy", json={"text": VACANCY, "replace": True})
        assert same.json()["changed"] is False
        assert (await http.get(f"{base}")).json()["resume_count"] == 2
        assert (await http.get(f"{base}/requirements")).json() == stored
        assert _code(await http.post(f"{base}/requirements/extract")) == (409, "requirements_exist")
        assert len(extraction_client.requests) == 1

        again = await http.post(f"{base}/requirements/extract", json={"replace": True})
        assert again.status_code == 200
        results = (await http.get(f"{base}/results")).json()
        assert results["evaluated"] == []
        assert [c["filename"] for c in results["not_evaluated"]] == ["a.txt", "b.txt"]
        listed = (await http.get(f"{base}/resumes")).json()
        assert {resume["status"] for resume in listed} == {"pending"}

        await _drop_last_and_evaluate(http, runner, base)
        ranked = (await http.get(f"{base}/results")).json()
        assert [(c["rank"], c["filename"]) for c in ranked["evaluated"]] == [(1, "a.txt"), (2, "b.txt")]


async def test_reextraction_with_zero_items_keeps_requirements_and_ratings(api_settings: Settings) -> None:
    attempts = 1 + api_settings.extraction_llm_validation_retries
    extraction_client = FakeLlmClient([EXTRACTION, *[extraction_json()] * attempts])

    async with _serve(api_settings, extraction_client, FakeLlmClient([RATINGS_A])) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _drop_last_and_evaluate(http, runner, base)
        requirements = (await http.get(f"{base}/requirements")).json()
        results = (await http.get(f"{base}/results")).json()

        again = await http.post(f"{base}/requirements/extract", json={"replace": True})

        assert _code(again) == (502, "llm_failed")
        assert again.json()["detail"]["message"] == EXTRACTION_FAILED_MESSAGE
        assert (await http.get(f"{base}/requirements")).json() == requirements
        assert (await http.get(f"{base}/results")).json() == results
        assert len(results["evaluated"]) == 1

    assert len(extraction_client.requests) == 1 + attempts


async def test_failed_reextraction_is_reported_next_to_the_old_requirements(api_settings: Settings) -> None:
    extraction_client = FakeLlmClient([EXTRACTION, LlmProviderError("Provider error"), EXTRACTION])

    async with _serve(api_settings, extraction_client, FakeLlmClient([])) as (http, _):
        base = await _new_session(http)
        reported = []
        for _attempt in range(3):
            await http.post(f"{base}/requirements/extract", json={"replace": True})
            session = (await http.get(base)).json()
            reported.append((session["extraction_failed"], session["requirement_count"]))

    assert reported == [(False, 3), (True, 3), (False, 3)]


async def test_over_long_extracted_requirement_accepts_its_unchanged_text(api_settings: Settings) -> None:
    long_text = "x" * 500
    settings = api_settings.model_copy(update={"extraction_llm_validation_retries": 0})
    extraction_client = FakeLlmClient([extraction_json((Category.CRITICAL.value, long_text, DJANGO_QUOTE))])

    async with _serve(settings, extraction_client, FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        (item,) = (await http.post(f"{base}/requirements/extract")).json()["items"]
        url = f"{base}/requirements/{item['id']}"

        changed = await http.patch(url, json={"text": f"{long_text}y"})
        unchanged = await http.patch(url, json={"text": long_text})

    assert _code(changed) == (422, "invalid_requirement")
    assert unchanged.status_code == 200
    (kept,) = unchanged.json()["items"]
    assert (kept["text"], kept["source"], kept["text_too_long"]) == (long_text, "llm", True)


async def test_requirement_says_where_its_quote_is_in_the_vacancy_also_after_an_edit(api_settings: Settings) -> None:
    extraction_client = FakeLlmClient([extraction_json((Category.CRITICAL.value, "Django", DJANGO_QUOTE))])

    async with _serve(api_settings, extraction_client, FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        (item,) = (await http.post(f"{base}/requirements/extract")).json()["items"]
        text = (await http.get(f"{base}/vacancy")).json()["text"]
        (edited,) = (await http.patch(f"{base}/requirements/{item['id']}", json={"text": "Edited"})).json()["items"]

    place = item["quote_place"]
    assert text[place["start"] : place["end"]] == DJANGO_QUOTE
    assert (edited["source"], edited["quote_place"]) == ("manual", place)


async def test_results_and_csv_show_the_model_each_candidate_was_rated_with(api_settings: Settings) -> None:
    evaluation_client = FakeLlmClient([RATINGS_A, RATINGS_B])

    async with _serve(api_settings, FakeLlmClient([EXTRACTION]), evaluation_client) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _drop_last_and_evaluate(http, runner, base)
        first_model = evaluation_client.model
        evaluation_client.model = "switched-model"
        await _post_resume(http, base, "b.txt", RESUME_B)
        assert (await http.post(f"{base}/evaluation")).status_code == 202
        await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)

        results = (await http.get(f"{base}/results")).json()
        csv_response = await http.get(f"{base}/results.csv")

    assert {c["filename"]: c["model"] for c in results["evaluated"]} == {
        "a.txt": first_model,
        "b.txt": "switched-model",
    }
    rows = list(csv.reader(io.StringIO(csv_response.content.decode("utf-8-sig"))))
    assert {(row[1], row[12]) for row in rows[1:]} == {("a.txt", first_model), ("b.txt", "switched-model")}


async def _new_session(http: httpx.AsyncClient, vacancy: str | None = VACANCY) -> str:
    base = f"/api/sessions/{(await http.post('/api/sessions')).json()['session_id']}"
    if vacancy is not None:
        await http.put(f"{base}/vacancy", json={"text": vacancy})
    return base


def _code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


@pytest.mark.parametrize(
    ("error", "expected", "retry_after"),
    [
        (LlmRateLimitError(7.2), (503, "llm_rate_limited"), "8"),
        (LlmRateLimitError(None), (503, "llm_rate_limited"), None),
        (LlmProviderError("Provider error"), (502, "llm_failed"), None),
    ],
)
async def test_extraction_llm_errors_reach_the_client_with_mapped_status(
    api_settings: Settings, error: LlmError, expected: tuple[int, str], retry_after: str | None
) -> None:
    settings = api_settings.model_copy(update={"extraction_llm_max_retries": 0})

    async with _serve(settings, FakeLlmClient([error]), FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)

        response = await http.post(f"{base}/requirements/extract")

    assert (_code(response), response.headers.get("retry-after")) == (expected, retry_after)
    assert response.json()["detail"]["message"] == str(error)


async def test_rate_limit_during_a_repair_still_stores_the_extracted_requirements(api_settings: Settings) -> None:
    extraction = extraction_json(
        (Category.CRITICAL.value, "Django knowledge", DJANGO_QUOTE),
        (Category.MUST_HAVE.value, "Kubernetes", "нема такої цитати"),
    )
    extraction_client = FakeLlmClient([extraction, LlmRateLimitError(3600)])

    async with _serve(api_settings, extraction_client, FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        response = await http.post(f"{base}/requirements/extract")
        stored = (await http.get(f"{base}/requirements")).json()["items"]

    assert response.status_code == 200
    assert [(item["text"], item["quote_confirmed"]) for item in stored] == [
        ("Django knowledge", True),
        ("Kubernetes", False),
    ]
    assert len(extraction_client.requests) == 2


async def test_unusable_extraction_is_502_llm_failed(api_settings: Settings) -> None:
    settings = api_settings.model_copy(update={"extraction_llm_validation_retries": 0})

    async with _serve(settings, FakeLlmClient(["not json"]), FakeLlmClient([])) as (http, _runner):
        response = await http.post(f"{await _new_session(http)}/requirements/extract")

    assert _code(response) == (502, "llm_failed")
    assert response.json()["detail"]["message"] == EXTRACTION_FAILED_MESSAGE


async def test_vacancy_extract_upload_and_session_management(api_settings: Settings, clock: Clock) -> None:
    async with _serve(api_settings, FakeLlmClient([]), FakeLlmClient([]), clock) as (http, _runner):
        base = await _new_session(http, vacancy=None)
        assert _code(await http.get(f"{base}/vacancy")) == (409, "no_vacancy")
        assert _code(await _post_resume(http, base, "a.txt", RESUME_A)) == (409, "no_vacancy")

        assert (await http.put(f"{base}/vacancy", json={"text": VACANCY})).json() == {
            "name": "",
            "char_count": len(VACANCY),
            "changed": True,
        }
        assert (await http.get(f"{base}/vacancy")).json() == {"name": "", "text": VACANCY}
        unchanged = await http.put(f"{base}/vacancy", json={"text": VACANCY})
        assert (unchanged.status_code, unchanged.json()["changed"]) == (200, False)
        assert _code(await http.put(f"{base}/vacancy", json={"text": VACANCY + " Ще."})) == (409, "vacancy_exists")
        same = await http.put(f"{base}/vacancy", json={"text": VACANCY, "replace": True})
        assert (same.status_code, same.json()["changed"]) == (200, False)
        other = await http.put(f"{base}/vacancy", json={"text": VACANCY + " Ще.", "replace": True})
        assert (other.status_code, other.json()["changed"]) == (200, True)

        uploaded = await http.post("/api/files/text", files={"file": ("cv.txt", RESUME_A.encode(), "text/plain")})
        assert uploaded.json()["text"] == RESUME_A
        unsupported = await http.post(
            "/api/files/text", files={"file": ("cv.exe", b"data", "application/octet-stream")}
        )
        assert _code(unsupported) == (415, "unsupported_format")

        assert (await http.delete(base)).status_code == 204
        assert _code(await http.get(base)) == (404, "session_not_found")

        expiring = await _new_session(http)
        clock.current += timedelta(hours=api_settings.session_ttl_hours, seconds=1)
        assert _code(await http.get(expiring)) == (404, "session_not_found")


async def test_vacancy_replacement_keeps_the_resumes(api_settings: Settings) -> None:
    async with _serve(api_settings, FakeLlmClient([]), FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        uploaded = (await _post_resume(http, base, "a.txt", RESUME_A)).json()["resume"]

        await http.put(f"{base}/vacancy", json={"text": VACANCY + " Ще.", "replace": True})

        assert (await http.get(f"{base}/resumes")).json() == [uploaded]
        again = await _post_resume(http, base, "a-again.txt", RESUME_A)
        assert (again.status_code, again.json()["resume"]) == (200, uploaded)


async def test_requirement_editing_rules(api_settings: Settings) -> None:
    async with _serve(api_settings, FakeLlmClient([]), FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        assert _code(await http.post(f"{base}/evaluation")) == (409, "no_included_requirements")

        added = await http.post(f"{base}/requirements", json={"category": "critical", "text": "  Django  "})
        (item,) = added.json()["items"]
        assert (added.status_code, item["text"], item["source"]) == (201, "Django", "manual")
        requirement_id = item["id"]
        too_long = await http.post(f"{base}/requirements", json={"category": "critical", "text": "x" * 500})
        assert _code(too_long) == (422, "invalid_requirement")
        assert _code(await http.delete(f"{base}/requirements/{requirement_id}")) == (409, "last_requirement")
        for number in range(5):
            full = await http.post(f"{base}/requirements", json={"category": "critical", "text": f"Skill {number}"})
        assert [r["included"] for r in full.json()["items"]] == [True] * 5 + [False]
        assert _code(await http.patch(f"{base}/requirements/999", json={"text": "Go"})) == (
            404,
            "requirement_not_found",
        )
        stale = {"critical": [requirement_id], "must_have": [], "nice_to_have": []}
        assert _code(await http.put(f"{base}/requirements/order", json=stale)) == (409, "requirements_changed")
        deleted = await http.delete(f"{base}/requirements/{requirement_id}")
        assert deleted.status_code == 200
        assert [r["included"] for r in deleted.json()["items"]] == [True] * 5

        assert _code(await http.delete(f"{base}/requirements/{requirement_id}")) == (404, "requirement_not_found")
        assert _code(await http.post(f"{base}/requirements/extract")) == (409, "requirements_exist")


async def test_resume_rules_text_delete_and_failed_resume_flow(api_settings: Settings) -> None:
    settings = api_settings.model_copy(update={"max_resumes_per_session": 2})
    evaluation_client = FakeLlmClient([LlmProviderError("down"), RATINGS_B_ALL, RATINGS_A_ALL])

    async with _serve(settings, FakeLlmClient([EXTRACTION]), evaluation_client) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")

        assert _code(await _post_resume(http, base, "short.txt", "tiny")) == (422, "text_too_short")
        assert _code(await _post_resume(http, base, "long.txt", "x" * 20000)) == (422, "text_too_long")
        first = (await _post_resume(http, base, "a.txt", RESUME_A)).json()["resume"]
        second = (await _post_resume(http, base, "b.txt", RESUME_B)).json()["resume"]
        assert _code(await _post_resume(http, base, "c.txt", RESUME_A + " other")) == (409, "resume_limit_reached")
        assert (await http.get(f"{base}/resumes/{first['id']}/text")).json() == {"text": RESUME_A}
        assert _code(await http.get(f"{base}/resumes/999/text")) == (404, "resume_not_found")

        await http.post(f"{base}/evaluation")
        await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)
        resumes = (await http.get(f"{base}/resumes")).json()
        assert [(r["filename"], r["status"]) for r in resumes] == [("a.txt", "failed"), ("b.txt", "done")]
        assert resumes[0]["error"] == "Provider error: down"
        pending_row = list(
            csv.reader(io.StringIO((await http.get(f"{base}/results.csv")).content.decode("utf-8-sig")))
        )[-1]
        assert pending_row[1:4] == ["a.txt", "no", "failed"]
        assert pending_row[-1] == "Provider error: down"

        assert (await http.post(f"{base}/evaluation")).status_code == 202
        await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)
        resumes = (await http.get(f"{base}/resumes")).json()
        assert [(r["status"], r["error"]) for r in resumes] == [("done", None), ("done", None)]
        assert len(evaluation_client.requests) == 3

        assert _code(await http.delete(f"{base}/resumes/999")) == (404, "resume_not_found")
        assert (await http.delete(f"{base}/resumes/{second['id']}")).status_code == 204
        assert (await http.get(f"{base}")).json()["resume_count"] == 1


# ---- concurrent changes of one session (SPEC section 8.8) ----


class _Gate:
    def __init__(self) -> None:
        self.reached = asyncio.Event()
        self.release = asyncio.Event()


def _gate_first_call(mocker: MockerFixture, target: object, name: str) -> _Gate:
    """After its first call ran, `target.name` waits for `release`: the check is made, the write is not."""
    gate, original, calls = _Gate(), getattr(target, name), 0

    async def gated(*args: object, **kwargs: object) -> object:
        nonlocal calls
        result = await original(*args, **kwargs)
        calls += 1
        if calls == 1:
            gate.reached.set()
            await asyncio.wait_for(gate.release.wait(), WAIT_SECONDS)
        return result

    mocker.patch.object(target, name, side_effect=gated)
    return gate


async def _still_waiting(task: asyncio.Task[httpx.Response]) -> bool:
    done, _ = await asyncio.wait({task}, timeout=PROBE_SECONDS)
    return not done


async def test_requirement_added_during_a_running_extraction_waits_for_it(
    api_settings: Settings,
) -> None:
    extraction_client = GatedLlmClient([EXTRACTION, EXTRACTION])

    async with _serve(api_settings, extraction_client, FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        extraction_client.release.set()
        first = (await http.post(f"{base}/requirements/extract")).json()
        extraction_client.release.clear()
        extraction_client.started.clear()
        second = asyncio.create_task(http.post(f"{base}/requirements/extract", json={"replace": True}))
        await asyncio.wait_for(extraction_client.started.wait(), WAIT_SECONDS)
        body = {"category": "must_have", "text": "Kubernetes"}
        adding = asyncio.create_task(http.post(f"{base}/requirements", json=body))

        assert await _still_waiting(adding)
        extraction_client.release.set()
        extracted, added = await asyncio.wait_for(asyncio.gather(second, adding), WAIT_SECONDS)

        assert (extracted.status_code, added.status_code) == (200, 201)
        listed = (await http.get(f"{base}/requirements")).json()
        new_ids = [item["id"] for item in extracted.json()["items"]]
        assert [item["id"] for item in listed["items"]] == [*new_ids, added.json()["items"][-1]["id"]]
        assert set(new_ids).isdisjoint(item["id"] for item in first["items"])
        assert (await http.get(f"{base}/results")).status_code == 200


async def test_vacancy_replaced_during_an_extraction_leaves_no_requirements_of_the_old_vacancy(
    api_settings: Settings,
) -> None:
    extraction_client = GatedLlmClient([EXTRACTION])

    async with _serve(api_settings, extraction_client, FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http)
        extracting = asyncio.create_task(http.post(f"{base}/requirements/extract"))
        await asyncio.wait_for(extraction_client.started.wait(), WAIT_SECONDS)
        new_vacancy = VACANCY + " Ще одна вимога."
        replacing = asyncio.create_task(http.put(f"{base}/vacancy", json={"text": new_vacancy, "replace": True}))

        assert await _still_waiting(replacing)
        extraction_client.release.set()
        extracted, replaced = await asyncio.wait_for(asyncio.gather(extracting, replacing), WAIT_SECONDS)

        assert (extracted.status_code, replaced.status_code, replaced.json()["changed"]) == (200, 200, True)
        assert (await http.get(f"{base}/requirements")).json()["items"] == []
        assert (await http.get(f"{base}/vacancy")).json() == {"name": "", "text": new_vacancy}


async def test_simultaneous_uploads_of_the_same_text_give_one_created_and_one_duplicate(
    api_settings: Settings, mocker: MockerFixture
) -> None:
    async with _serve_app(api_settings, FakeLlmClient([]), FakeLlmClient([])) as (http, app):
        base = await _new_session(http)
        gate = _gate_first_call(mocker, app.state.repository, "find_resume_by_hash")
        first = asyncio.create_task(_post_resume(http, base, "a.txt", RESUME_A))
        await asyncio.wait_for(gate.reached.wait(), WAIT_SECONDS)
        second = asyncio.create_task(_post_resume(http, base, "a-copy.txt", RESUME_A))

        assert await _still_waiting(second)
        gate.release.set()
        created, duplicate = await asyncio.wait_for(asyncio.gather(first, second), WAIT_SECONDS)

        assert (created.status_code, duplicate.status_code) == (201, 200)
        assert duplicate.json() == {"resume": created.json()["resume"], "duplicate": True}
        assert len((await http.get(f"{base}/resumes")).json()) == 1


async def test_simultaneous_uploads_never_exceed_the_resume_limit(
    api_settings: Settings, mocker: MockerFixture
) -> None:
    settings = api_settings.model_copy(update={"max_resumes_per_session": 1})
    async with _serve_app(settings, FakeLlmClient([]), FakeLlmClient([])) as (http, app):
        base = await _new_session(http)
        gate = _gate_first_call(mocker, app.state.repository, "count_resumes")
        first = asyncio.create_task(_post_resume(http, base, "a.txt", RESUME_A))
        await asyncio.wait_for(gate.reached.wait(), WAIT_SECONDS)
        second = asyncio.create_task(_post_resume(http, base, "b.txt", RESUME_B))

        assert await _still_waiting(second)
        gate.release.set()
        accepted, rejected = await asyncio.wait_for(asyncio.gather(first, second), WAIT_SECONDS)

        assert (accepted.status_code, _code(rejected)) == (201, (409, "resume_limit_reached"))
        assert len((await http.get(f"{base}/resumes")).json()) == 1


async def test_one_evaluation_start_finishes_the_resumes_left_by_a_rate_limit(api_settings: Settings) -> None:
    settings = api_settings.model_copy(update={"evaluation_llm_max_retries": 0})
    evaluation_client = FakeLlmClient([LlmRateLimitError(12.0), RATINGS_A_ALL, RATINGS_B_ALL])

    async with _serve(settings, FakeLlmClient([EXTRACTION]), evaluation_client) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _post_resume(http, base, "b.txt", RESUME_B)
        await http.post(f"{base}/evaluation")
        await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)
        stopped = [r["status"] for r in (await http.get(f"{base}/resumes")).json()]

        assert (await http.post(f"{base}/evaluation")).status_code == 202
        await asyncio.wait_for(runner.wait(base.rsplit("/", 1)[1]), WAIT_SECONDS)
        finished = [r["status"] for r in (await http.get(f"{base}/resumes")).json()]

    assert (stopped, finished) == (["failed", "pending"], ["done", "done"])
    assert len(evaluation_client.requests) == 3


async def test_simultaneous_evaluation_starts_evaluate_each_failed_resume_once(
    api_settings: Settings, mocker: MockerFixture
) -> None:
    failures = [LlmProviderError("down"), LlmProviderError("down")]
    evaluation_client = FakeLlmClient([*failures, RATINGS_A_ALL, RATINGS_B_ALL])

    async with _serve_app(api_settings, FakeLlmClient([EXTRACTION]), evaluation_client) as (http, app):
        base = await _new_session(http)
        session_id = base.rsplit("/", 1)[1]
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _post_resume(http, base, "b.txt", RESUME_B)
        await http.post(f"{base}/evaluation")
        await asyncio.wait_for(app.state.runner.wait(session_id), WAIT_SECONDS)
        gate = _gate_first_call(mocker, app.state.repository, "requeue_failed")
        first = asyncio.create_task(http.post(f"{base}/evaluation"))
        await asyncio.wait_for(gate.reached.wait(), WAIT_SECONDS)
        second = asyncio.create_task(http.post(f"{base}/evaluation"))

        assert await _still_waiting(second)
        gate.release.set()
        responses = await asyncio.wait_for(asyncio.gather(first, second), WAIT_SECONDS)
        while app.state.runner.is_running(session_id):
            await asyncio.wait_for(app.state.runner.wait(session_id), WAIT_SECONDS)

        assert [response.status_code for response in responses] == [202, 202]
        assert [r["status"] for r in (await http.get(f"{base}/resumes")).json()] == ["done", "done"]
        assert len(evaluation_client.requests) == 4  # two failed runs and one per resume after them


async def test_edit_racing_an_evaluation_start_waits_and_stops_the_evaluation(
    api_settings: Settings, mocker: MockerFixture
) -> None:
    async with _serve_app(api_settings, FakeLlmClient([]), _StallingClient([])) as (http, app):
        base = await _new_session(http)
        body = {"category": "critical", "text": "Django"}
        requirement_id = (await http.post(f"{base}/requirements", json=body)).json()["items"][0]["id"]
        await _post_resume(http, base, "a.txt", RESUME_A)
        gate = _gate_first_call(mocker, app.state.repository, "list_requirements")
        start = asyncio.create_task(http.post(f"{base}/evaluation"))
        await asyncio.wait_for(gate.reached.wait(), WAIT_SECONDS)
        edit = asyncio.create_task(http.patch(f"{base}/requirements/{requirement_id}", json={"text": "Flask"}))

        assert await _still_waiting(edit)
        gate.release.set()
        started, edited = await asyncio.wait_for(asyncio.gather(start, edit), WAIT_SECONDS)

        assert (started.status_code, edited.status_code) == (202, 200)
        status = (await http.get(f"{base}/evaluation")).json()
        assert (status["running"], status["pending"], status["processing"]) == (False, 1, 0)


async def test_delete_of_a_resume_claimed_after_the_check_is_refused(
    api_settings: Settings, mocker: MockerFixture
) -> None:
    async with _serve_app(api_settings, FakeLlmClient([]), FakeLlmClient([])) as (http, app):
        base = await _new_session(http)
        resume_id = (await _post_resume(http, base, "a.txt", RESUME_A)).json()["resume"]["id"]
        gate = _gate_first_call(mocker, app.state.repository, "get_resume")
        deleting = asyncio.create_task(http.delete(f"{base}/resumes/{resume_id}"))
        await asyncio.wait_for(gate.reached.wait(), WAIT_SECONDS)

        claimed = await app.state.repository.claim_next_pending(base.rsplit("/", 1)[1])  # the runner's claim
        gate.release.set()
        response = await asyncio.wait_for(deleting, WAIT_SECONDS)

        assert (claimed.id, _code(response)) == (resume_id, (409, "resume_processing"))
        assert [r["status"] for r in (await http.get(f"{base}/resumes")).json()] == ["processing"]


async def test_vacancy_with_a_lone_surrogate_is_stored_with_a_replacement_char(api_settings: Settings) -> None:
    async with _serve(api_settings, FakeLlmClient([]), FakeLlmClient([])) as (http, _runner):
        base = await _new_session(http, vacancy=None)

        response = await http.put(
            f"{base}/vacancy",
            content=json.dumps({"text": f"{VACANCY} \ud800"}),
            headers={"content-type": "application/json"},
        )

        assert response.status_code == 200
        assert (await http.get(f"{base}/vacancy")).json() == {"name": "", "text": f"{VACANCY} \ufffd"}


async def test_extract_rejects_a_docx_that_unpacks_over_the_limit(api_settings: Settings) -> None:
    settings = api_settings.model_copy(update={"max_file_bytes": 10_000})
    data = compact_docx_bytes("a" * 50_000)
    assert len(data) < settings.max_file_bytes

    async with _serve(settings, FakeLlmClient([]), FakeLlmClient([])) as (http, _runner):
        response = await http.post("/api/files/text", files={"file": ("cv.docx", data)})

    assert _code(response) == (413, "file_too_large")


# ---- edits after an evaluation (SPEC sections 8.2 and 8.5) ----


class _StallingClient(FakeLlmClient):
    """Answers the scripted calls; every later call sets `stalled` and never returns."""

    def __init__(self, responses: list[str | LlmError]) -> None:
        super().__init__(responses)
        self.stalled = asyncio.Event()
        self._left = len(responses)

    async def complete_json(self, request: LlmRequest) -> str:
        if self._left:
            self._left -= 1
            return await super().complete_json(request)
        self.requests.append(request)
        self.stalled.set()
        await asyncio.Event().wait()
        raise AssertionError  # unreachable: the wait ends only by cancellation


@dataclass
class _Evaluated:
    """A session with two evaluated resumes: `a.txt` ranked first, `b.txt` second."""

    http: httpx.AsyncClient
    app: FastAPI
    base: str
    client: FakeLlmClient
    requirement_ids: list[int]

    async def results(self) -> dict[str, Any]:
        response = await self.http.get(f"{self.base}/results")
        assert response.status_code == 200
        results: dict[str, Any] = response.json()
        return results

    async def ranked(self) -> dict[str, dict[str, Any]]:
        return {c["filename"]: c for c in (await self.results())["evaluated"]}

    async def patch(self, index: int, text: str) -> None:
        url = f"{self.base}/requirements/{self.requirement_ids[index]}"
        assert (await self.http.patch(url, json={"text": text})).status_code == 200

    async def delete(self, index: int) -> httpx.Response:
        return await self.http.delete(f"{self.base}/requirements/{self.requirement_ids[index]}")

    async def reorder(self, critical: list[int], must_have: list[int], nice_to_have: list[int]) -> None:
        """Reorder by requirement index."""
        lists = {"critical": critical, "must_have": must_have, "nice_to_have": nice_to_have}
        body = {category: [self.requirement_ids[i] for i in indexes] for category, indexes in lists.items()}
        assert (await self.http.put(f"{self.base}/requirements/order", json=body)).status_code == 200

    async def evaluate(self) -> None:
        await _evaluate(self.http, self.app.state.runner, self.base)


@asynccontextmanager
async def _evaluated(settings: Settings, *later: str) -> AsyncIterator[_Evaluated]:
    """Requirements are Django (critical), Python (must have), Docker (nice to have)."""
    client = FakeLlmClient([RATINGS_A_ALL, RATINGS_B_ALL, *later])
    async with _serve_app(settings, FakeLlmClient([EXTRACTION, EXTRACTION]), client) as (http, app):
        base = await _new_session(http)
        items = (await http.post(f"{base}/requirements/extract")).json()["items"]
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _post_resume(http, base, "b.txt", RESUME_B)
        context = _Evaluated(http, app, base, client, [item["id"] for item in items])
        await context.evaluate()
        assert [c["filename"] for c in (await context.results())["evaluated"]] == ["a.txt", "b.txt"]
        yield context


def _scores(ranked: dict[str, dict[str, Any]]) -> dict[str, float]:
    return {name: candidate["score"] for name, candidate in ranked.items()}


def _rated(ranked: dict[str, dict[str, Any]]) -> dict[str, list[int]]:
    return {name: sorted(r["requirement_id"] for r in c["ratings"]) for name, c in ranked.items()}


async def test_deleting_a_requirement_recalculates_without_the_llm(api_settings: Settings) -> None:
    async with _evaluated(api_settings) as session:
        before = _scores(await session.ranked())

        assert (await session.delete(2)).status_code == 200

        after = await session.ranked()
        assert len(session.client.requests) == 2
        assert all(after[name]["score"] > score for name, score in before.items())
        assert _rated(after) == dict.fromkeys(("a.txt", "b.txt"), session.requirement_ids[:2])


async def test_changing_a_category_gives_a_new_score_and_group_without_the_llm(api_settings: Settings) -> None:
    async with _evaluated(api_settings) as session:
        before = await session.ranked()
        assert before["b.txt"]["group"] == "critical_partly_met"

        await session.reorder([0, 1], [], [2])

        after = await session.ranked()
        assert len(session.client.requests) == 2
        assert after["b.txt"]["group"] == "critical_not_found"
        assert after["b.txt"]["score"] != before["b.txt"]["score"]


async def _assert_only_requirement_is_requested(session: _Evaluated, text: str) -> None:
    """Both resumes wait; one more evaluation asks for `text` alone and ranks them with every rating."""
    results = await session.results()
    assert results["evaluated"] == []
    assert [(c["filename"], c["status"]) for c in results["not_evaluated"]] == [
        ("a.txt", "pending"),
        ("b.txt", "pending"),
    ]

    await session.evaluate()

    added = session.client.requests[2:]
    assert len(added) == 2
    for request, resume in zip(added, (RESUME_A, RESUME_B), strict=True):
        assert resume in request.user
        assert schema_ids(request.schema, "ratings") == ["R1"]
        assert text in request.user
        assert "Django knowledge" not in request.user
        assert "Docker" not in request.user
    items = (await session.http.get(f"{session.base}/requirements")).json()["items"]
    every_id = [item["id"] for item in items]
    assert _rated(await session.ranked()) == {"a.txt": every_id, "b.txt": every_id}


NEW_RATING = ratings_json(("R1", 0, "No evidence", None))


async def test_added_requirement_is_the_only_one_requested(api_settings: Settings) -> None:
    async with _evaluated(api_settings, NEW_RATING, NEW_RATING) as session:
        body = {"category": "must_have", "text": "Kubernetes"}
        assert (await session.http.post(f"{session.base}/requirements", json=body)).status_code == 201

        await _assert_only_requirement_is_requested(session, "Kubernetes")


async def test_changed_text_is_the_only_one_requested(api_settings: Settings) -> None:
    async with _evaluated(api_settings, NEW_RATING, NEW_RATING) as session:
        # the middle requirement, so the changed text is not the first of the sent ones
        await session.patch(1, "Kubernetes")

        await _assert_only_requirement_is_requested(session, "Kubernetes")


async def test_the_last_requirement_cannot_be_deleted_and_keeps_the_ranking(api_settings: Settings) -> None:
    async with _evaluated(api_settings) as session:
        for index in (2, 1):
            assert (await session.delete(index)).status_code == 200
        before = await session.results()

        assert _code(await session.delete(0)) == (409, "last_requirement")

        assert await session.results() == before
        assert [c["filename"] for c in before["evaluated"]] == ["a.txt", "b.txt"]
        assert len(session.client.requests) == 2


async def test_edit_during_an_evaluation_stops_it_and_keeps_the_stored_ratings(api_settings: Settings) -> None:
    client = _StallingClient([RATINGS_A_ALL])

    async with _serve(api_settings, FakeLlmClient([EXTRACTION]), client) as (http, _runner):
        base = await _new_session(http)
        items = (await http.post(f"{base}/requirements/extract")).json()["items"]
        await _post_resume(http, base, "a.txt", RESUME_A)
        await _post_resume(http, base, "b.txt", RESUME_B)
        assert (await http.post(f"{base}/evaluation")).status_code == 202
        await asyncio.wait_for(client.stalled.wait(), WAIT_SECONDS)

        ids = [item["id"] for item in items]
        order = {"critical": ids[:2], "must_have": [], "nice_to_have": ids[2:]}
        edited = await asyncio.wait_for(http.put(f"{base}/requirements/order", json=order), WAIT_SECONDS)

        assert edited.status_code == 200
        status = (await http.get(f"{base}/evaluation")).json()
        assert status == {"running": False, "pending": 1, "processing": 0, "done": 1, "failed": 0}
        results = (await http.get(f"{base}/results")).json()
        assert [(c["filename"], len(c["ratings"])) for c in results["evaluated"]] == [("a.txt", 3)]
        assert [(c["filename"], c["status"]) for c in results["not_evaluated"]] == [("b.txt", "pending")]


async def test_deleted_resume_leaves_the_results_and_the_ranks_close_up(api_settings: Settings) -> None:
    async with _evaluated(api_settings) as session:
        first = (await session.ranked())["a.txt"]["resume_id"]

        assert (await session.http.delete(f"{session.base}/resumes/{first}")).status_code == 204

        results = await session.results()
        assert [(c["rank"], c["filename"]) for c in results["evaluated"]] == [(1, "b.txt")]
        assert results["not_evaluated"] == []


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        pytest.param("POST", "/requirements/extract", {"replace": True}, id="reextraction"),
        pytest.param("PUT", "/vacancy", {"text": f"{VACANCY} Ще.", "replace": True}, id="new_vacancy"),
    ],
)
async def test_replacement_keeps_the_resumes_without_ratings(
    api_settings: Settings, method: str, suffix: str, body: dict[str, Any]
) -> None:
    async with _evaluated(api_settings) as session:
        response = await session.http.request(method, f"{session.base}{suffix}", json=body)

        assert response.status_code == 200
        results = await session.results()
        assert results["evaluated"] == []
        assert [(c["filename"], c["status"]) for c in results["not_evaluated"]] == [
            ("a.txt", "pending"),
            ("b.txt", "pending"),
        ]
        session_id = session.base.rsplit("/", 1)[1]
        assert await session.app.state.repository.list_ratings(session_id) == []


async def test_delete_during_an_extraction_answers_at_once_and_leaves_nothing(api_settings: Settings) -> None:
    client = GatedLlmClient([EXTRACTION])

    async with _serve_app(api_settings, client, FakeLlmClient([])) as (http, app):
        base = await _new_session(http)
        session_id = base.rsplit("/", 1)[1]
        extraction = asyncio.create_task(http.post(f"{base}/requirements/extract"))
        await asyncio.wait_for(client.started.wait(), WAIT_SECONDS)
        assert (await http.get(base)).json()["extracting"] is True

        deleted = await asyncio.wait_for(http.delete(base), WAIT_SECONDS)

        assert deleted.status_code == 204
        assert _code(await asyncio.wait_for(extraction, WAIT_SECONDS)) == (404, "session_not_found")
        assert await app.state.repository.get_session(session_id) is None
        assert await app.state.repository.list_requirements(session_id) == []


async def test_delete_during_an_evaluation_stops_it(api_settings: Settings) -> None:
    client = _StallingClient([])

    async with _serve(api_settings, FakeLlmClient([EXTRACTION]), client) as (http, runner):
        base = await _new_session(http)
        await http.post(f"{base}/requirements/extract")
        await _post_resume(http, base, "a.txt", RESUME_A)
        await http.post(f"{base}/evaluation")
        await asyncio.wait_for(client.stalled.wait(), WAIT_SECONDS)

        deleted = await asyncio.wait_for(http.delete(base), WAIT_SECONDS)

        assert deleted.status_code == 204
        assert not runner.is_running(base.rsplit("/", 1)[1])
        assert _code(await http.get(base)) == (404, "session_not_found")


async def test_restart_evaluates_every_resume_from_scratch(api_settings: Settings) -> None:
    async with _evaluated(api_settings, RATINGS_A_ALL, RATINGS_B_ALL) as context:
        started = await context.http.post(f"{context.base}/evaluation", json={"restart": True})
        await context.app.state.runner.wait(context.base.rsplit("/", 1)[1])

        assert started.status_code == 202
        assert len(context.client.requests) == 4
        assert [len(c["ratings"]) for c in (await context.results())["evaluated"]] == [3, 3]
