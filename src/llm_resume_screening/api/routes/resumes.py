"""Resume routes; see specs/resume-screening-prototype/SPEC.md sections 8.3 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import get_active_session, get_app_settings, get_repository, get_runner
from llm_resume_screening.api.schemas import ResumeAddedOut, ResumeIn, ResumeOut, ResumeTextOut
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Resume, Session
from llm_resume_screening.services import resumes_service
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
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
async def add_resume(
    body: ResumeIn,
    response: Response,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ResumeAddedOut:
    result = await resumes_service.add_resume(repo, session, body.filename, body.text, settings)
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
) -> Response:
    await resumes_service.delete_resume(repo, session, resume_id)
    return Response(status_code=204)


@router.post("/{resume_id}/retry")
async def retry_resume(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
) -> ResumeOut:
    resume = await resumes_service.retry_resume(repo, session, resume_id)
    runner.start(session.id)
    return _to_out(resume)
