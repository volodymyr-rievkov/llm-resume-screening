"""App factory and lifespan; see docs/specs/resume-screening-prototype/SPEC.md sections 9.3 and 10."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import aiosqlite
from fastapi import FastAPI

from llm_resume_screening.api.dependencies import Clock
from llm_resume_screening.api.errors import (
    EXTRACTION_ERROR_TYPES,
    LLM_ERROR_TYPES,
    app_error_handler,
    extraction_error_handler,
    llm_error_handler,
)
from llm_resume_screening.api.routes import (
    config,
    evaluation,
    files,
    health,
    requirements,
    results,
    resumes,
    sessions,
    vacancy,
)
from llm_resume_screening.config import Settings, get_settings
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.llm.openai_client import OpenAiCompatibleClient
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.errors import AppError
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.extraction_registry import ExtractionRegistry
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.database import connect
from llm_resume_screening.storage.repository import Repository

CLEANUP_INTERVAL_SECONDS = 3600
API_PREFIX = "/api"


def utc_now() -> datetime:
    return datetime.now(UTC)


async def _cleanup_loop(repo: Repository, ttl: timedelta, sleep: Sleep) -> None:
    while True:
        await sleep(CLEANUP_INTERVAL_SECONDS)
        with contextlib.suppress(Exception):  # a failed pass is retried on the next one
            await repo.delete_expired_sessions(ttl)


async def _stop(app: FastAPI, conn: aiosqlite.Connection) -> None:
    """Shutdown in order: cleanup task, runner, connection; skips what never started."""
    cleanup_task = getattr(app.state, "cleanup_task", None)
    if cleanup_task:
        cleanup_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await cleanup_task
    if runner := getattr(app.state, "runner", None):
        await runner.cancel_all()
    await conn.close()


def create_app(
    settings: Settings | None = None,
    extraction_client: LlmProviderClient | None = None,
    evaluation_client: LlmProviderClient | None = None,
    now: Clock = utc_now,
    sleep: Sleep = asyncio.sleep,
) -> FastAPI:
    settings = settings or get_settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        conn = await connect(settings.database_path)
        try:
            repo = Repository(conn, now)
            ttl = timedelta(hours=settings.session_ttl_hours)
            await repo.delete_expired_sessions(ttl)
            await repo.reset_processing()
            app.state.repository = repo
            app.state.extraction_client = extraction_client or OpenAiCompatibleClient(settings.extraction_llm)
            app.state.evaluation_client = evaluation_client or OpenAiCompatibleClient(settings.evaluation_llm)
            app.state.runner = EvaluationRunner(repo, app.state.evaluation_client, settings)
            app.state.cleanup_task = asyncio.create_task(_cleanup_loop(repo, ttl, sleep))
            yield
        finally:
            await _stop(app, conn)

    app = FastAPI(lifespan=lifespan)
    app.state.settings = settings
    app.state.clock = now
    app.state.session_locks = SessionLocks()
    app.state.extraction_registry = ExtractionRegistry()
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    for extraction_type in EXTRACTION_ERROR_TYPES:
        app.add_exception_handler(extraction_type, extraction_error_handler)  # type: ignore[arg-type]
    for error_type in LLM_ERROR_TYPES:
        app.add_exception_handler(error_type, llm_error_handler)
    for module in (health, files, config, sessions, vacancy, requirements, resumes, evaluation, results):
        app.include_router(module.router, prefix=API_PREFIX)
    return app
