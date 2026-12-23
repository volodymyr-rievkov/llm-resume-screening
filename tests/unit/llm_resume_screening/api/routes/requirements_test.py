from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import Category, Requirement
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.services import requirements_service
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError
from tests.shared.constants import EXTRACTION_FAILED_MESSAGE
from tests.shared.factories.domain import RequirementFactory

SERVICE_ERROR = AppError(ErrorCode.REQUIREMENTS_LOCKED, "locked")


def _url(session, suffix: str = "") -> str:
    return f"/api/sessions/{session.id}/requirements{suffix}"


def _requirement(session, **kwargs) -> Requirement:
    return RequirementFactory.build(session_id=session.id, **kwargs)


def _out(requirement: Requirement, *, text_too_long: bool = False) -> dict[str, Any]:
    return {**requirement.model_dump(mode="json", exclude={"session_id"}), "text_too_long": text_too_long}


async def test_get_lists_items_limits_and_approved(http, repo, use_session):
    session = use_session(requirements_approved=True)
    items = [_requirement(session, text="short"), _requirement(session, text="other")]
    repo.list_requirements.return_value = items

    response = await http.get(_url(session))

    assert response.status_code == 200
    assert response.json() == {
        "items": [_out(item) for item in items],
        "limits": {category.value: limit for category, limit in CATEGORY_LIMITS.items()},
        "approved": True,
    }
    repo.list_requirements.assert_awaited_once_with(session.id)


async def test_text_too_long_flag_flips_one_char_over_the_allowed_length(http, repo, settings, use_session):
    session = use_session()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    at_limit = _requirement(session, text="x" * limit)
    over = _requirement(session, text="x" * (limit + 1))
    repo.list_requirements.return_value = [at_limit, over]

    items = (await http.get(_url(session))).json()["items"]

    assert [item["text_too_long"] for item in items] == [False, True]


@pytest.mark.parametrize(
    ("kwargs", "replace"),
    [({}, False), ({"json": {}}, False), ({"json": {"replace": False}}, False), ({"json": {"replace": True}}, True)],
)
async def test_extract_runs_service_with_clients_and_replace(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, runner, settings, use_session, extraction_client, kwargs, replace
):
    session = use_session(requirements_approved=False)
    items = [_requirement(session)]
    run = mocker.patch.object(requirements_service, "run_extraction", return_value=items)

    response = await http.post(_url(session, "/extract"), **kwargs)

    assert response.status_code == 200
    assert response.json()["items"] == [_out(items[0])]
    assert response.json()["approved"] is False
    run.assert_awaited_once_with(repo, extraction_client, runner, session, settings, replace=replace)


async def test_extract_replacing_approved_session_answers_not_approved(http, mocker: MockerFixture, use_session):
    session = use_session(requirements_approved=True)
    mocker.patch.object(requirements_service, "run_extraction", return_value=[])

    response = await http.post(_url(session, "/extract"), json={"replace": True})

    assert (response.status_code, response.json()["approved"]) == (200, False)


@pytest.mark.parametrize(
    ("error", "expected", "retry_after"),
    [
        (AppError(ErrorCode.REQUIREMENTS_APPROVED, "approved"), (409, "requirements_approved"), None),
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


async def test_post_adds_requirement_with_201(http, mocker: MockerFixture, repo, settings, use_session):
    session = use_session()
    created = _requirement(session)
    add = mocker.patch.object(requirements_service, "add_requirement", return_value=created)

    response = await http.post(_url(session), json={"category": "must_have", "text": "Python"})

    assert (response.status_code, response.json()) == (201, _out(created))
    add.assert_awaited_once_with(repo, session, Category.MUST_HAVE, "Python", settings)


async def test_post_rejects_unknown_category_with_default_422(http, use_session):
    session = use_session()

    response = await http.post(_url(session), json={"category": "other", "text": "Python"})

    assert response.status_code == 422


async def test_post_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(requirements_service, "add_requirement", side_effect=AppError(ErrorCode.CATEGORY_FULL, "full"))

    response = await http.post(_url(session), json={"category": "critical", "text": "Python"})

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "category_full")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"text": "new"}, {"text": "new", "category": None, "included": None}),
        ({"category": "critical", "included": False}, {"text": None, "category": Category.CRITICAL, "included": False}),
        ({}, {"text": None, "category": None, "included": None}),
    ],
)
async def test_patch_passes_only_given_fields(http, mocker: MockerFixture, repo, settings, use_session, body, expected):  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    session = use_session()
    updated = _requirement(session)
    update = mocker.patch.object(requirements_service, "update_requirement", return_value=updated)

    response = await http.patch(_url(session, "/7"), json=body)

    assert (response.status_code, response.json()) == (200, _out(updated))
    update.assert_awaited_once_with(repo, session, 7, settings=settings, **expected)


async def test_patch_flags_too_long_text(http, mocker: MockerFixture, settings, use_session):
    session = use_session()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    mocker.patch.object(
        requirements_service, "update_requirement", return_value=_requirement(session, text="x" * (limit + 1))
    )

    assert (await http.patch(_url(session, "/7"), json={})).json()["text_too_long"] is True


async def test_patch_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(
        requirements_service, "update_requirement", side_effect=AppError(ErrorCode.REQUIREMENT_NOT_FOUND, "nf")
    )

    response = await http.patch(_url(session, "/7"), json={})

    assert (response.status_code, response.json()["detail"]["code"]) == (404, "requirement_not_found")


async def test_delete_returns_204(http, mocker: MockerFixture, repo, use_session):
    session = use_session()
    delete = mocker.patch.object(requirements_service, "delete_requirement")

    response = await http.delete(_url(session, "/7"))

    assert (response.status_code, response.content) == (204, b"")
    delete.assert_awaited_once_with(repo, session, 7)


async def test_delete_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(requirements_service, "delete_requirement", side_effect=SERVICE_ERROR)

    assert (await http.delete(_url(session, "/7"))).status_code == 409


async def test_approve_returns_204(http, mocker: MockerFixture, repo, settings, use_session):
    session = use_session()
    approve = mocker.patch.object(requirements_service, "approve_requirements")

    response = await http.post(_url(session, "/approve"))

    assert (response.status_code, response.content) == (204, b"")
    approve.assert_awaited_once_with(repo, session, settings)


async def test_approve_passes_service_error_through(http, mocker: MockerFixture, use_session):
    session = use_session()
    mocker.patch.object(
        requirements_service, "approve_requirements", side_effect=AppError(ErrorCode.NO_INCLUDED_REQUIREMENTS, "none")
    )

    response = await http.post(_url(session, "/approve"))

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "no_included_requirements")


async def test_extract_exhausted_attempts_answers_502_with_the_spec_message(
    http, mocker: MockerFixture, use_session, extraction_client
):
    session = use_session(vacancy_text="Vacancy text", requirements_approved=False)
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
    http, mocker: MockerFixture, use_session, method, suffix, body, service
):
    session = use_session()
    called = mocker.patch.object(requirements_service, service, return_value=_requirement(session))

    response = await http.request(
        method, _url(session, suffix), content=body, headers={"content-type": "application/json"}
    )

    assert response.is_success
    assert called.await_args is not None
    assert "a\ufffdb" in (*called.await_args.args, *called.await_args.kwargs.values())
