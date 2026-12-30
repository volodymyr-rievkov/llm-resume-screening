"""Session routes; see docs/specs/resume-screening-prototype/SPEC.md sections 9.3 and 10."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_extraction_registry,
    get_repository,
    get_runner,
    get_session_locks,
)
from llm_resume_screening.api.schemas import SessionCreatedOut, SessionOut
from llm_resume_screening.domain.models import Session
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.extraction_registry import ExtractionRegistry
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions")


@router.post("", status_code=HTTPStatus.CREATED)
async def create_session(repo: Annotated[Repository, Depends(get_repository)]) -> SessionCreatedOut:
    return SessionCreatedOut(session_id=(await repo.create_session()).id)


@router.get("/{session_id}")
async def get_session(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    registry: Annotated[ExtractionRegistry, Depends(get_extraction_registry)],
) -> SessionOut:
    return SessionOut(
        session_id=session.id,
        has_vacancy=session.vacancy_text is not None,
        requirement_count=len(await repo.list_requirements(session.id)),
        resume_count=await repo.count_resumes(session.id),
        extracting=registry.is_running(session.id),
        extraction_failed=registry.has_failed(session.id),
    )


@router.delete("/{session_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_session(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
    registry: Annotated[ExtractionRegistry, Depends(get_extraction_registry)],
) -> Response:
    await registry.cancel(session.id)  # first: the extraction holds the lock
    async with locks.hold(repo, session.id):
        await runner.cancel(session.id)
        await repo.delete_session(session.id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
