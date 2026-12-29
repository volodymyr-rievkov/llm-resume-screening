"""Every route that changes a session does its work inside `SessionLocks.hold`; SPEC section 8.8."""

from collections.abc import Callable
from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.services import requirements_service, resumes_service
from llm_resume_screening.services.resumes_service import AddResumeResult
from tests.shared.constants import MIN_TEXT_CHARS
from tests.shared.factories.domain import RequirementFactory, ResumeFactory

VACANCY_TEXT = "v" * MIN_TEXT_CHARS
REQUIREMENT_BODY = {"category": "critical", "text": "Python"}
Work = Callable[[Any, Any, MockerFixture], Any]  # (repo, runner, mocker) -> the mock that does the route's work


def _service(module: Any, name: str) -> Work:
    return lambda _repo, _runner, mocker: mocker.patch.object(module, name)


CASES = [
    pytest.param("DELETE", "", None, {}, lambda repo, _r, _m: repo.delete_session, None, id="delete_session"),
    pytest.param(
        "PUT",
        "/vacancy",
        {"text": VACANCY_TEXT},
        {"vacancy_text": None},
        lambda repo, _r, _m: repo.set_vacancy,
        None,
        id="put_vacancy",
    ),
    pytest.param(
        "PATCH",
        "/vacancy",
        {"name": "Backend"},
        {"vacancy_text": VACANCY_TEXT},
        lambda repo, _r, _m: repo.set_vacancy_name,
        None,
        id="patch_vacancy",
    ),
    pytest.param(
        "POST",
        "/requirements/extract",
        None,
        {},
        _service(requirements_service, "run_extraction"),
        None,
        id="extract_requirements",
    ),
    pytest.param(
        "POST",
        "/requirements",
        REQUIREMENT_BODY,
        {},
        _service(requirements_service, "add_requirement"),
        None,
        id="add_requirement",
    ),
    pytest.param(
        "PATCH",
        "/requirements/5",
        {"text": "Go"},
        {},
        _service(requirements_service, "update_requirement"),
        None,
        id="update_requirement",
    ),
    pytest.param(
        "PUT",
        "/requirements/order",
        {"critical": [5], "must_have": [], "nice_to_have": []},
        {},
        _service(requirements_service, "reorder_requirements"),
        None,
        id="reorder_requirements",
    ),
    pytest.param(
        "DELETE",
        "/requirements/5",
        None,
        {},
        _service(requirements_service, "delete_requirement"),
        None,
        id="delete_requirement",
    ),
    pytest.param(
        "POST",
        "/resumes",
        {"filename": "cv.txt", "text": "resume"},
        {},
        _service(resumes_service, "add_resume"),
        AddResumeResult(resume=ResumeFactory.build(), duplicate=False),
        id="add_resume",
    ),
    pytest.param(
        "DELETE", "/resumes/5", None, {}, _service(resumes_service, "delete_resume"), None, id="delete_resume"
    ),
    pytest.param(
        "POST",
        "/evaluation",
        None,
        {},
        lambda _repo, runner, _m: runner.start,
        None,
        id="start_evaluation",
    ),
]


@pytest.mark.parametrize(("method", "suffix", "body", "session_kwargs", "work", "result"), CASES)
async def test_route_does_its_work_while_holding_the_session_lock(  # noqa: PLR0913, PLR0917 - one fixture per collaborator
    http, mocker: MockerFixture, repo, runner, locks, use_session, method, suffix, body, session_kwargs, work, result
):
    session = use_session(**session_kwargs)
    repo.list_requirements.return_value = [RequirementFactory.build(included=True)]
    repo.list_unrated_requirement_ids.return_value = set()
    target = work(repo, runner, mocker)

    def record(*_args: Any, **_kwargs: Any) -> Any:
        locks.events.append("work")
        return result

    target.side_effect = record
    url = f"/api/sessions/{session.id}{suffix}"

    response = await http.request(method, url, json=body)

    assert response.status_code < 400
    assert locks.held == [(repo, session.id)]
    assert locks.events == ["enter", "work", "exit"]


async def test_start_evaluation_checks_the_requirements_inside_the_lock(http, repo, runner, locks, use_session):
    session = use_session()

    def read(_session_id: str) -> list[Any]:
        locks.events.append("read")
        return []

    repo.list_requirements.side_effect = read

    response = await http.post(f"/api/sessions/{session.id}/evaluation")

    assert (response.status_code, response.json()["detail"]["code"]) == (409, "no_included_requirements")
    assert locks.events == ["enter", "read", "exit"]
    repo.requeue_failed.assert_not_called()
    runner.start.assert_not_called()


async def test_put_vacancy_compares_with_the_fresh_vacancy(http, repo, locks, use_session):
    session = use_session(vacancy_text=None)
    stored = "s" * MIN_TEXT_CHARS
    locks.fresh = session.model_copy(update={"vacancy_text": stored})

    response = await http.put(f"/api/sessions/{session.id}/vacancy", json={"text": stored})

    assert response.json() == {"name": "", "char_count": len(stored), "changed": False}
    repo.set_vacancy.assert_not_called()
