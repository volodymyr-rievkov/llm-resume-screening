import asyncio
from datetime import UTC, timedelta
from typing import Any

import pytest
from fastapi import FastAPI

from llm_resume_screening.api import app as app_module
from llm_resume_screening.api.app import CLEANUP_INTERVAL_SECONDS, create_app, utc_now
from llm_resume_screening.config import Settings
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.extraction_registry import ExtractionRegistry
from llm_resume_screening.services.session_locks import SessionLocks
from tests.shared.fake_llm import FakeLlmClient

WAIT_SECONDS = 5


def _build(settings: Settings, sleep: Sleep, **kwargs: Any) -> FastAPI:
    kwargs.setdefault("extraction_client", FakeLlmClient([]))
    kwargs.setdefault("evaluation_client", FakeLlmClient([]))
    return create_app(settings, sleep=sleep, **kwargs)


def test_utc_now_is_timezone_aware():
    assert utc_now().tzinfo is UTC


def test_create_app_stores_settings_and_clock(settings, forever):
    clock = object()

    app = _build(settings, forever, now=clock)

    assert (app.state.settings, app.state.clock) == (settings, clock)


def test_create_app_creates_one_session_locks_object(settings, forever):
    app = _build(settings, forever)

    assert isinstance(app.state.session_locks, SessionLocks)
    assert _build(settings, forever).state.session_locks is not app.state.session_locks


def test_create_app_creates_one_extraction_registry(settings, forever):
    app = _build(settings, forever)

    assert isinstance(app.state.extraction_registry, ExtractionRegistry)
    assert _build(settings, forever).state.extraction_registry is not app.state.extraction_registry


def test_create_app_defaults_to_cached_settings_and_utc_clock(mocker, settings, forever):
    mocker.patch.object(app_module, "get_settings", return_value=settings)

    app = create_app(sleep=forever)

    assert (app.state.settings, app.state.clock) == (settings, utc_now)


async def test_startup_cleans_expired_sessions_and_resets_processing(settings, repo, db, forever):
    app = _build(settings, forever)

    async with app.router.lifespan_context(app):
        repo.delete_expired_sessions.assert_awaited_once_with(timedelta(hours=settings.session_ttl_hours))
        repo.reset_processing.assert_awaited_once_with()
        db.connect.assert_awaited_once_with(settings.database_path)
        db.repository_class.assert_called_once_with(db.conn, app.state.clock)
        assert app.state.repository is repo


async def test_shutdown_cancels_cleanup_task_and_closes_connection(settings, db, forever):
    app = _build(settings, forever)

    async with app.router.lifespan_context(app):
        task = app.state.cleanup_task
        assert not task.done()

    assert task.cancelled()
    db.conn.close.assert_awaited_once_with()


async def test_cleanup_loop_repeats_every_interval(settings, repo, db, forever):
    sleeps: list[float] = []
    second_cleanup = asyncio.Event()

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) > 1:
            await forever(seconds)

    async def deleted(_ttl: timedelta) -> int:
        if repo.delete_expired_sessions.await_count == 2:
            second_cleanup.set()
        return 0

    repo.delete_expired_sessions.side_effect = deleted
    app = _build(settings, sleep)

    async with app.router.lifespan_context(app):
        await asyncio.wait_for(second_cleanup.wait(), timeout=WAIT_SECONDS)

    assert sleeps[0] == CLEANUP_INTERVAL_SECONDS == 3600


async def test_builds_clients_from_profiles_and_gives_runner_the_evaluation_client(mocker, settings, repo, db, forever):
    extraction, evaluation = mocker.Mock(), mocker.Mock()
    client_class = mocker.patch.object(app_module, "OpenAiCompatibleClient", side_effect=[extraction, evaluation])
    runner_class = mocker.patch.object(app_module, "EvaluationRunner", autospec=True)
    app = create_app(settings, sleep=forever)

    async with app.router.lifespan_context(app):
        assert client_class.call_args_list == [
            mocker.call(settings.extraction_llm),
            mocker.call(settings.evaluation_llm),
        ]
        runner_class.assert_called_once_with(repo, evaluation, settings)
        assert (app.state.extraction_client, app.state.evaluation_client) == (extraction, evaluation)
        assert app.state.runner is runner_class.return_value


async def test_injected_clients_are_used_instead_of_building(mocker, settings, repo, db, forever):
    client_class = mocker.patch.object(app_module, "OpenAiCompatibleClient")
    runner_class = mocker.patch.object(app_module, "EvaluationRunner", autospec=True)
    extraction, evaluation = FakeLlmClient([]), FakeLlmClient([])
    app = create_app(settings, extraction_client=extraction, evaluation_client=evaluation, sleep=forever)

    async with app.router.lifespan_context(app):
        client_class.assert_not_called()
        runner_class.assert_called_once_with(repo, evaluation, settings)
        assert (app.state.extraction_client, app.state.evaluation_client) == (extraction, evaluation)


async def test_shutdown_cancels_cleanup_then_runner_then_closes_connection(mocker, settings, db, forever, runner):
    mocker.patch.object(app_module, "EvaluationRunner", return_value=runner)
    app = _build(settings, forever)
    order: list[str] = []

    async def cancel_all() -> None:
        order.append("cancel_all" if app.state.cleanup_task.done() else "cancel_all before cleanup ended")

    async def close() -> None:
        order.append("close")

    runner.cancel_all.side_effect = cancel_all
    db.conn.close.side_effect = close

    async with app.router.lifespan_context(app):
        pass

    assert order == ["cancel_all", "close"]


async def test_failing_cleanup_pass_does_not_end_loop_or_break_shutdown(settings, repo, db, forever):
    after_next_pass = asyncio.Event()

    async def sleep(seconds: float) -> None:
        if repo.delete_expired_sessions.await_count >= 3:  # startup, failing and next pass are over
            after_next_pass.set()
            await forever(seconds)

    repo.delete_expired_sessions.side_effect = [0, RuntimeError("database is locked"), 0]
    app = _build(settings, sleep)

    async with app.router.lifespan_context(app):
        await asyncio.wait_for(after_next_pass.wait(), timeout=WAIT_SECONDS)

    db.conn.close.assert_awaited_once_with()


@pytest.mark.parametrize("step", ["delete_expired_sessions", "reset_processing"])
async def test_failing_startup_step_closes_connection_and_propagates(settings, repo, db, forever, step):
    getattr(repo, step).side_effect = RuntimeError("startup failed")
    app = _build(settings, forever)

    with pytest.raises(RuntimeError, match="startup failed"):
        async with app.router.lifespan_context(app):
            pytest.fail("the lifespan body must not run")

    db.conn.close.assert_awaited_once_with()


async def test_failing_startup_cancels_what_was_started(mocker, settings, db, forever, runner):
    mocker.patch.object(app_module, "EvaluationRunner", return_value=runner)
    mocker.patch.object(app_module, "_cleanup_loop", new=mocker.Mock(side_effect=RuntimeError("startup failed")))
    app = _build(settings, forever)

    with pytest.raises(RuntimeError, match="startup failed"):
        async with app.router.lifespan_context(app):
            pytest.fail("the lifespan body must not run")

    runner.cancel_all.assert_awaited_once_with()
    db.conn.close.assert_awaited_once_with()
