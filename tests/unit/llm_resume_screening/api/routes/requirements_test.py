from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import Category, Requirement
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.services import requirements_service
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError
from tests.shared.constants import EXTRACTION_FAILED_MESSAGE
from tests.shared.factories.domain import RequirementFactory

SERVICE_ERROR = AppError(ErrorCode.LAST_REQUIREMENT)
ORDER_BODY = {"critical": [2], "must_have": [1], "nice_to_have": []}


def _url(session, suffix: str = "") -> str:
    return f"/api/sessions/{session.id}/requirements{suffix}"


def _requirement(session, **kwargs) -> Requirement:
    return RequirementFactory.build(session_id=session.id, **kwargs)


def _out(requirement: Requirement, *, text_too_long: bool = False, rated: bool = True) -> dict[str, Any]:
    dumped = requirement.model_dump(mode="json", exclude={"session_id"})
    return {**dumped, "text_too_long": text_too_long, "rated": rated, "quote_place": None}


def _store(repo, session, *unrated: int, count: int = 2) -> list[Requirement]:
    items = [_requirement(session, id=i, text=f"item {i}") for i in range(1, count + 1)]
    repo.list_requirements.return_value = items
    repo.list_unrated_requirement_ids.return_value = set(unrated)
    return items


def _listing(items: list[Requirement]) -> dict[str, Any]:
    return {"items": [_out(item) for item in items]}


async def test_get_lists_items_with_rated_false_for_the_unrated(http, repo, use_session):
    session = use_session()
    first, second = _store(repo, session, 2)

    response = await http.get(_url(session))

    assert response.status_code == 200
    assert response.json() == {"items": [_out(first), _out(second, rated=False)]}
    repo.list_requirements.assert_awaited_once_with(session.id)
    repo.list_unrated_requirement_ids.assert_awaited_once_with(session.id)


@pytest.mark.parametrize(
    ("vacancy_text", "place"), [("We need Python", {"start": 8, "end": 14}), ("Other", None), (None, None)]
)
async def test_get_says_where_a_quote_is_in_the_vacancy(http, repo, use_session, vacancy_text, place):
    session = use_session(vacancy_text=vacancy_text)
    repo.list_requirements.return_value = [_requirement(session, quote="Python", quote_confirmed=True)]
    repo.list_unrated_requirement_ids.return_value = set()

    (item,) = (await http.get(_url(session))).json()["items"]

    assert item["quote_place"] == place


async def test_text_too_long_flag_flips_one_char_over_the_allowed_length(http, repo, settings, use_session):
    session = use_session()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    at_limit = _requirement(session, text="x" * limit)
    over = _requirement(session, text="x" * (limit + 1))
    repo.list_requirements.return_value = [at_limit, over]
    repo.list_unrated_requirement_ids.return_value = set()

    items = (await http.get(_url(session))).json()["items"]

    assert [item["text_too_long"] for item in items] == [False, True]


@pytest.mark.parametrize(
    ("kwargs", "replace"),
    [({}, False), ({"json": {}}, False), ({"json": {"replace": False}}, False), ({"json": {"replace": True}}, True)],
)
async def test_extract_runs_service_with_clients_and_replace(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, runner, settings, use_session, extraction_client, kwargs, replace
):
    session = use_session()
    items = _store(repo, session)
    run = mocker.patch.object(requirements_service, "run_extraction")

    response = await http.post(_url(session, "/extract"), **kwargs)

    assert response.status_code == 200
    assert response.json() == _listing(items)
    run.assert_awaited_once_with(repo, extraction_client, runner, session, settings, replace=replace)


@pytest.mark.parametrize(
    ("error", "expected", "retry_after"),
    [
        (AppError(ErrorCode.REQUIREMENTS_EXIST, "exist"), (409, "requirements_exist"), None),
        (ExtractionFailedError("no valid extraction"), (502, "llm_failed"), None),
        (LlmProviderError("provider down"), (502, "llm_failed"), None),
        (LlmTransientError("5xx"), (502, "llm_failed"), None),
        (LlmRateLimitError(7.2), (503, "llm_rate_limited"), "8"),
        (LlmRateLimitError(None), (503, "llm_rate_limited"), None),
    ],
)
async def test_extract_maps_errors(http, mocker: MockerFixture, use_session, error, expected, retry_after):  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    session = use_session()
    mocker.patch.object(requirements_service, "run_extraction", side_effect=error)

    response = await http.post(_url(session, "/extract"))

    assert (response.status_code, response.json()["detail"]["code"]) == expected
    assert response.json()["detail"]["message"] == str(error)
    assert response.headers.get("Retry-After") == retry_after


async def test_post_adds_and_answers_201_with_the_list(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, runner, settings, use_session
):
    session = use_session()
    items = _store(repo, session)
    add = mocker.patch.object(requirements_service, "add_requirement")

    response = await http.post(_url(session), json={"category": "must_have", "text": "Python"})

    assert (response.status_code, response.json()) == (201, _listing(items))
    add.assert_awaited_once_with(repo, runner, session, Category.MUST_HAVE, "Python", settings)


async def test_post_rejects_unknown_category_with_default_422(http, use_session):
    session = use_session()

    response = await http.post(_url(session), json={"category": "other", "text": "Python"})

    assert response.status_code == 422


async def test_post_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    error = AppError(ErrorCode.INVALID_REQUIREMENT, "bad")
    mocker.patch.object(requirements_service, "add_requirement", side_effect=error)

    response = await http.post(_url(session), json={"category": "critical", "text": "Python"})

    assert (response.status_code, response.json()["detail"]["code"]) == (422, "invalid_requirement")


async def test_patch_changes_the_text_and_answers_with_the_list(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, runner, settings, use_session
):
    session = use_session()
    items = _store(repo, session)
    update = mocker.patch.object(requirements_service, "update_requirement")

    response = await http.patch(_url(session, "/7"), json={"text": "new"})

    assert (response.status_code, response.json()) == (200, _listing(items))
    update.assert_awaited_once_with(repo, runner, session, 7, "new", settings)


@pytest.mark.parametrize("body", [{}, {"text": None}, {"category": "critical"}, {"included": False}])
async def test_patch_without_a_text_is_rejected(http, mocker: MockerFixture, use_session, body):
    session = use_session()
    update = mocker.patch.object(requirements_service, "update_requirement")

    assert (await http.patch(_url(session, "/7"), json=body)).status_code == 422
    update.assert_not_awaited()


async def test_patch_flags_too_long_text(http, mocker: MockerFixture, repo, settings, use_session):
    session = use_session()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    repo.list_requirements.return_value = [_requirement(session, text="x" * (limit + 1))]
    repo.list_unrated_requirement_ids.return_value = set()
    mocker.patch.object(requirements_service, "update_requirement")

    response = await http.patch(_url(session, "/7"), json={"text": "new"})

    assert response.json()["items"][0]["text_too_long"] is True


async def test_patch_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(
        requirements_service, "update_requirement", side_effect=AppError(ErrorCode.REQUIREMENT_NOT_FOUND, "nf")
    )

    response = await http.patch(_url(session, "/7"), json={"text": "new"})

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "requirement_not_found")


async def test_put_order_reorders_and_answers_with_the_list(http, mocker: MockerFixture, repo, runner, use_session):
    session = use_session()
    items = _store(repo, session)
    reorder = mocker.patch.object(requirements_service, "reorder_requirements")

    response = await http.put(_url(session, "/order"), json=ORDER_BODY)

    assert (response.status_code, response.json()) == (200, _listing(items))
    reorder.assert_awaited_once_with(repo, runner, session, requirements_service.RequirementsOrder(**ORDER_BODY))


async def test_put_order_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    error = AppError(ErrorCode.REQUIREMENTS_CHANGED)
    mocker.patch.object(requirements_service, "reorder_requirements", side_effect=error)

    response = await http.put(_url(session, "/order"), json=ORDER_BODY)

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "requirements_changed")


async def test_delete_answers_200_with_the_list(http, mocker: MockerFixture, repo, runner, use_session):
    session = use_session()
    items = _store(repo, session)
    delete = mocker.patch.object(requirements_service, "delete_requirement")

    response = await http.delete(_url(session, "/7"))

    assert (response.status_code, response.json()) == (200, _listing(items))
    delete.assert_awaited_once_with(repo, runner, session, 7)


async def test_delete_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(requirements_service, "delete_requirement", side_effect=SERVICE_ERROR)

    response = await http.delete(_url(session, "/7"))

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "last_requirement")


async def test_approve_route_is_gone(http, use_session):
    session = use_session()

    assert (await http.post(_url(session, "/approve"))).status_code == 405  # the path only matches /{requirement_id}


async def test_extract_exhausted_attempts_answers_502_with_the_spec_message(
    http, mocker: MockerFixture, repo, use_session, extraction_client
):
    session = use_session(vacancy_text="Vacancy text")
    repo.list_requirements.return_value = []
    mocker.patch.object(extraction_client, "complete_json", return_value="not json")

    response = await http.post(_url(session, "/extract"))

    assert response.status_code == 502
    assert response.json()["detail"] == {"code": "llm_failed", "message": EXTRACTION_FAILED_MESSAGE}


@pytest.mark.parametrize(
    ("method", "suffix", "body", "service"),
    [
        ("POST", "", rb'{"category": "critical", "text": "a\ud800b"}', "add_requirement"),
        ("PATCH", "/7", rb'{"text": "a\ud800b"}', "update_requirement"),
    ],
)
async def test_text_reaches_the_service_without_lone_surrogates(  # noqa: PLR0913, PLR0917 - fixtures + params
    http, mocker: MockerFixture, repo, use_session, method, suffix, body, service
):
    session = use_session()
    _store(repo, session)
    called = mocker.patch.object(requirements_service, service)

    response = await http.request(
        method, _url(session, suffix), content=body, headers={"content-type": "application/json"}
    )

    assert response.is_success
    assert called.await_args is not None
    assert "a\ufffdb" in (*called.await_args.args, *called.await_args.kwargs.values())
