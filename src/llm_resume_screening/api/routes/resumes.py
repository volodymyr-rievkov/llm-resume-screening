"""Resume routes; see specs/resume-screening-prototype/SPEC.md sections 8.3 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_repository,
    get_runner,
    get_session_locks,
)
from llm_resume_screening.api.schemas import ResumeAddedOut, ResumeIn, ResumeOut, ResumeTextOut
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Resume, Session
from llm_resume_screening.services import resumes_service
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/resumes")


def _to_out(resume: Resume) -> ResumeOut:
    return ResumeOut(
        id=resume.id,
        filename=resume.filename,
        char_count=len(resume.text),
        status=resume.status,
        error=resume.error,
    )


@router.post("", status_code=201)
async def add_resume(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    body: ResumeIn,
    response: Response,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> ResumeAddedOut:
    async with locks.hold(repo, session.id) as fresh:
        result = await resumes_service.add_resume(repo, fresh, body.filename, body.text, settings)
    if result.duplicate:
        response.status_code = 200
    return ResumeAddedOut(resume=_to_out(result.resume), duplicate=result.duplicate)


@router.get("")
async def list_resumes(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> list[ResumeOut]:
    return [_to_out(r) for r in await repo.list_resumes(session.id)]


@router.get("/{resume_id}/text")
async def get_resume_text(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> ResumeTextOut:
    resume = await resumes_service.get_resume(repo, session, resume_id)
    return ResumeTextOut(text=resume.text)


@router.delete("/{resume_id}", status_code=204)
async def delete_resume(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> Response:
    async with locks.hold(repo, session.id) as fresh:
        await resumes_service.delete_resume(repo, fresh, resume_id)
    return Response(status_code=204)


@router.post("/{resume_id}/retry")
async def retry_resume(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> ResumeOut:
    async with locks.hold(repo, session.id) as fresh:
        resume = await resumes_service.retry_resume(repo, fresh, resume_id)
        runner.start(fresh.id)
    return _to_out(resume)
