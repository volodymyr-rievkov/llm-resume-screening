"""App lifespan with the real repository and runner on SQLite; SPEC sections 9.3 and 13."""

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest

from llm_resume_screening.api import app as app_module
from llm_resume_screening.api.app import CLEANUP_INTERVAL_SECONDS, create_app
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import ResumeStatus
from llm_resume_screening.llm.client import LlmRequest
from llm_resume_screening.storage.database import connect
from llm_resume_screening.storage.repository import Repository
from tests.integration.conftest import Clock
from tests.shared.factories.domain import NewRequirementFactory, NewResumeFactory
from tests.shared.fake_llm import FakeLlmClient

WAIT_SECONDS = 5


class _BlockingClient(FakeLlmClient):
    """Signals when a call starts, then never answers."""

    def __init__(self) -> None:
        super().__init__([])
        self.entered = asyncio.Event()

    async def complete_json(self, request: LlmRequest) -> str:
        self.entered.set()
        await asyncio.Event().wait()
        return ""


async def test_cleanup_loop_deletes_expired_sessions_and_keeps_fresh_ones(api_settings: Settings, clock: Clock) -> None:
    first_tick, second_sleep = asyncio.Event(), asyncio.Event()
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 1:
            await asyncio.wait_for(first_tick.wait(), timeout=WAIT_SECONDS)
            return
        second_sleep.set()  # the first cleanup pass is over
        await asyncio.Event().wait()

    app = create_app(
        api_settings, extraction_client=FakeLlmClient([]), evaluation_client=FakeLlmClient([]), now=clock, sleep=sleep
    )
    ttl = timedelta(hours=api_settings.session_ttl_hours)

    async with app.router.lifespan_context(app):
        repository: Repository = app.state.repository
        fresh_time = clock.current
        clock.current = fresh_time - ttl - timedelta(minutes=1)
        expired = await repository.create_session()
        clock.current = fresh_time
        fresh = await repository.create_session()

        first_tick.set()
        await asyncio.wait_for(second_sleep.wait(), timeout=WAIT_SECONDS)

        assert await repository.get_session(expired.id) is None
        assert await repository.get_session(fresh.id) == fresh
    assert sleeps[0] == CLEANUP_INTERVAL_SECONDS


async def test_leaving_the_lifespan_during_evaluation_leaves_the_resume_pending(
    api_settings: Settings, clock: Clock
) -> None:
    client = _BlockingClient()
    app = create_app(api_settings, extraction_client=FakeLlmClient([]), evaluation_client=client, now=clock)

    async with app.router.lifespan_context(app):
        repository: Repository = app.state.repository
        session = await repository.create_session()
        await repository.add_requirement(session.id, NewRequirementFactory.build(included=True))
        await repository.set_requirements_approved(session.id, approved=True)
        resume = await repository.add_resume(session.id, NewResumeFactory.build(status=ResumeStatus.PENDING))

        app.state.runner.start(session.id)
        await asyncio.wait_for(client.entered.wait(), timeout=WAIT_SECONDS)
        assert (await repository.get_resume(session.id, resume.id)).status == ResumeStatus.PROCESSING  # type: ignore[union-attr]

    conn = await connect(Path(api_settings.database_path))
    try:
        stored = await Repository(conn, clock).get_resume(session.id, resume.id)
    finally:
        await conn.close()
    assert stored is not None
    assert stored.status == ResumeStatus.PENDING


async def test_failing_startup_closes_the_connection(mocker, api_settings: Settings, clock: Clock) -> None:
    mocker.patch.object(Repository, "reset_processing", side_effect=RuntimeError("startup failed"))
    real_connect = connect
    closes: list[object] = []

    async def tracking_connect(path: Path):
        conn = await real_connect(path)
        closes.append(mocker.patch.object(conn, "close", wraps=conn.close))
        return conn

    mocker.patch.object(app_module, "connect", tracking_connect)
    app = create_app(api_settings, extraction_client=FakeLlmClient([]), evaluation_client=FakeLlmClient([]), now=clock)

    async def start() -> None:
        async with app.router.lifespan_context(app):
            pytest.fail("the lifespan body must not run")

    with pytest.raises(RuntimeError, match="startup failed"):
        await asyncio.wait_for(start(), timeout=WAIT_SECONDS)
    closes[0].assert_awaited_once_with()  # type: ignore[attr-defined]
