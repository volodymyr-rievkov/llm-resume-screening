"""Vacancy routes; see docs/specs/resume-screening-prototype/SPEC.md sections 6 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_repository,
    get_runner,
    get_session_locks,
)
from llm_resume_screening.api.schemas import VacancyIn, VacancyNameIn, VacancyNameOut, VacancyOut, VacancyTextOut
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.services.text_checks import check_length
from llm_resume_screening.storage.repository import Repository
from llm_resume_screening.text.cleaning import clean_text

router = APIRouter(prefix="/sessions/{session_id}/vacancy")


@router.put("")
async def put_vacancy(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    body: VacancyIn,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> VacancyOut:
    text = clean_text(body.text)
    check_length(text, settings, "vacancy")
    async with locks.hold(repo, session.id) as fresh:
        if text == fresh.vacancy_text:
            await repo.set_vacancy_name(fresh.id, body.name)
            return VacancyOut(name=body.name, char_count=len(text), changed=False)
        if fresh.vacancy_text is not None:
            if not body.replace:
                raise AppError(ErrorCode.VACANCY_EXISTS)
            await runner.cancel(fresh.id)
        await repo.set_vacancy(fresh.id, body.name, text)
    return VacancyOut(name=body.name, char_count=len(text), changed=True)


@router.patch("")
async def patch_vacancy(
    body: VacancyNameIn,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> VacancyNameOut:
    async with locks.hold(repo, session.id) as fresh:
        if fresh.vacancy_text is None:
            raise AppError(ErrorCode.NO_VACANCY)
        await repo.set_vacancy_name(fresh.id, body.name)
    return VacancyNameOut(name=body.name)


@router.get("")
async def get_vacancy(session: Annotated[Session, Depends(get_active_session)]) -> VacancyTextOut:
    if session.vacancy_text is None:
        raise AppError(ErrorCode.NO_VACANCY)
    return VacancyTextOut(name=session.vacancy_name or "", text=session.vacancy_text)
