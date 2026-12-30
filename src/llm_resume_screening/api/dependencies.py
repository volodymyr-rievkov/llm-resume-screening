"""Request-scoped accessors; see docs/specs/resume-screening-prototype/SPEC.md sections 9.3 and 10."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, cast

from fastapi import Depends, Request

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.extraction_registry import ExtractionRegistry
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

Clock = Callable[[], datetime]


def get_repository(request: Request) -> Repository:
    return cast("Repository", request.app.state.repository)


def get_runner(request: Request) -> EvaluationRunner:
    return cast("EvaluationRunner", request.app.state.runner)


def get_session_locks(request: Request) -> SessionLocks:
    return cast("SessionLocks", request.app.state.session_locks)


def get_extraction_registry(request: Request) -> ExtractionRegistry:
    return cast("ExtractionRegistry", request.app.state.extraction_registry)


def get_app_settings(request: Request) -> Settings:
    return cast("Settings", request.app.state.settings)


def get_clock(request: Request) -> Clock:
    return cast("Clock", request.app.state.clock)


def get_extraction_client(request: Request) -> LlmProviderClient:
    return cast("LlmProviderClient", request.app.state.extraction_client)


async def get_active_session(
    session_id: str,
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    clock: Annotated[Clock, Depends(get_clock)],
) -> Session:
    session = await repo.get_session(session_id)
    if session is not None and clock() - session.last_activity_at > timedelta(hours=settings.session_ttl_hours):
        await repo.delete_session(session_id)
        session = None
    if session is None:
        raise AppError(ErrorCode.SESSION_NOT_FOUND)
    await repo.touch_session(session_id)
    return session
