"""Resume routes; see docs/specs/resume-screening-prototype/SPEC.md sections 8.3 and 10."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_repository,
    get_session_locks,
)
from llm_resume_screening.api.schemas import (
    QuoteLocationOut,
    ResumeAddedOut,
    ResumeIn,
    ResumeOut,
    ResumeTextOut,
)
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.services import resumes_service
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository
from llm_resume_screening.text.quotes import find_quote

router = APIRouter(prefix="/sessions/{session_id}/resumes")


@router.post("", status_code=HTTPStatus.CREATED)
async def add_resume(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    body: ResumeIn,
    response: Response,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> ResumeAddedOut:
    async with locks.hold(repo, session.id) as fresh:
        result = await resumes_service.add_resume(
            repo, fresh, body.filename, body.text, settings, shortened=body.shortened
        )
    if result.duplicate:
        response.status_code = HTTPStatus.OK
    return ResumeAddedOut(resume=ResumeOut.from_domain(result.resume), duplicate=result.duplicate)


@router.get("")
async def list_resumes(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> list[ResumeOut]:
    return [ResumeOut.from_domain(r) for r in await repo.list_resumes(session.id)]


@router.get("/{resume_id}/text")
async def get_resume_text(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> ResumeTextOut:
    resume = await resumes_service.get_resume(repo, session, resume_id)
    return ResumeTextOut(text=resume.text)


@router.get("/{resume_id}/quotes")
async def get_quote_locations(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> list[QuoteLocationOut]:
    resume = await resumes_service.get_resume(repo, session, resume_id)
    locations = []
    for rating in await repo.list_ratings(session.id):
        # A rating of 0 counts as confirmed but has nothing to show.
        if rating.resume_id != resume.id or rating.rating == 0 or not (rating.quote and rating.evidence_confirmed):
            continue
        if place := find_quote(rating.quote, resume.text):
            locations.append(QuoteLocationOut(requirement_id=rating.requirement_id, start=place[0], end=place[1]))
    return locations


@router.delete("/{resume_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_resume(
    resume_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> Response:
    async with locks.hold(repo, session.id) as fresh:
        await resumes_service.delete_resume(repo, fresh, resume_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
