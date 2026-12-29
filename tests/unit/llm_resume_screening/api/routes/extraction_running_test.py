"""A running extraction: reported, refused twice and cancelled by deleting the session; SPEC 8.9 and 9.3."""

import asyncio
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from llm_resume_screening.api.dependencies import get_active_session, get_session_locks
from llm_resume_screening.domain.models import Category, Session
from llm_resume_screening.llm.client import LlmProviderError
from llm_resume_screening.services.session_locks import SessionLocks
from tests.shared.factories.domain import RequirementFactory, SessionFactory
from tests.shared.fake_llm import GatedLlmClient
from tests.shared.llm_responses import extraction_json

WAIT_SECONDS = 5
QUOTE = "Python developer"
VACANCY_TEXT = f"We need a {QUOTE} for our team."
EXTRACTION = extraction_json((Category.CRITICAL.value, "Python", QUOTE))


@pytest.fixture
def extraction_client() -> GatedLlmClient:
    return GatedLlmClient([EXTRACTION])


@pytest.fixture
def sessions(app: FastAPI, repo: Any) -> list[Session]:
    """Two stored sessions, behind a real `SessionLocks`; no requirements until they are replaced."""
    stored = {s.id: s for s in SessionFactory.batch(2, vacancy_text=VACANCY_TEXT)}
    locks = SessionLocks()
    repo.get_session.side_effect = stored.get
    repo.list_requirements.return_value = []
    repo.list_unrated_requirement_ids.return_value = set()
    repo.count_resumes.return_value = 0
    app.dependency_overrides[get_session_locks] = lambda: locks
    app.dependency_overrides[get_active_session] = lambda session_id: stored[session_id]
    return list(stored.values())


@pytest.fixture
def extract(http: httpx.AsyncClient, extraction_client: GatedLlmClient) -> Callable[..., Any]:
    """Send an extraction and return once it waits inside the LLM call."""

    async def send(session: Session) -> asyncio.Task[httpx.Response]:
        extraction_client.started.clear()
        request = asyncio.create_task(http.post(f"/api/sessions/{session.id}/requirements/extract"))
        await asyncio.wait_for(extraction_client.started.wait(), WAIT_SECONDS)
        return request

    return send


async def _extracting(http: httpx.AsyncClient, session: Session) -> bool:
    response = await asyncio.wait_for(http.get(f"/api/sessions/{session.id}"), WAIT_SECONDS)
    return bool(response.json()["extracting"])


async def test_running_extraction_is_reported_and_a_second_one_is_refused(
    http, repo, extraction_client, sessions, extract
):
    session, other = sessions
    assert not await _extracting(http, session)
    running = await extract(session)

    assert await _extracting(http, session)
    assert not await _extracting(http, other)
    second = await asyncio.wait_for(http.post(f"/api/sessions/{session.id}/requirements/extract"), WAIT_SECONDS)

    assert second.status_code == 409
    assert second.json()["detail"] == {
        "code": "extraction_running",
        "message": "The requirements are already being extracted.",
    }
    repo.list_requirements.return_value = [RequirementFactory.build()]
    repo.replace_requirements.assert_not_called()
    extraction_client.release.set()
    await asyncio.wait_for(running, WAIT_SECONDS)
    assert len(extraction_client.requests) == 1
    assert not await _extracting(http, session)


async def test_successful_extraction_is_no_longer_reported(http, repo, extraction_client, sessions, extract):
    session, _ = sessions
    running = await extract(session)

    extraction_client.release.set()
    response = await asyncio.wait_for(running, WAIT_SECONDS)

    assert response.status_code == 200
    repo.replace_requirements.assert_awaited_once()
    assert not await _extracting(http, session)


@pytest.mark.parametrize("extraction_client", [GatedLlmClient([LlmProviderError("Provider error")])])
async def test_failed_extraction_is_no_longer_reported(http, extraction_client, sessions, extract):
    session, _ = sessions
    running = await extract(session)

    extraction_client.release.set()
    response = await asyncio.wait_for(running, WAIT_SECONDS)

    assert response.status_code == 502
    assert not await _extracting(http, session)
    failed = [(await http.get(f"/api/sessions/{one.id}")).json()["extraction_failed"] for one in sessions]
    assert failed == [True, False]


async def test_delete_during_an_extraction_does_not_wait_for_the_llm(  # noqa: PLR0913, PLR0917 - one fixture per part
    http, repo, runner, extraction_client, sessions, extract
):
    session, other = sessions
    cancelled = await extract(session)
    going_on = await extract(other)

    deleted = await asyncio.wait_for(http.delete(f"/api/sessions/{session.id}"), WAIT_SECONDS)

    assert deleted.status_code == 204
    response = await asyncio.wait_for(cancelled, WAIT_SECONDS)
    assert (response.status_code, response.json()["detail"]["code"]) == (404, "session_not_found")
    repo.delete_session.assert_awaited_once_with(session.id)
    runner.cancel.assert_awaited_once_with(session.id)
    repo.replace_requirements.assert_not_called()
    assert await _extracting(http, other)

    extraction_client.release.set()
    finished = await asyncio.wait_for(going_on, WAIT_SECONDS)
    assert finished.status_code == 200
    repo.replace_requirements.assert_awaited_once()
    assert repo.replace_requirements.await_args.args[0] == other.id
