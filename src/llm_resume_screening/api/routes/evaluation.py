"""Evaluation routes; see docs/specs/resume-screening-prototype/SPEC.md sections 8.5 and 10."""

from collections import Counter
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import get_active_session, get_repository, get_runner, get_session_locks
from llm_resume_screening.api.schemas import EvaluationStart, EvaluationStatusOut
from llm_resume_screening.domain.models import ResumeStatus, Session
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/evaluation")


@router.post("", status_code=HTTPStatus.ACCEPTED)
async def start_evaluation(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
    body: EvaluationStart | None = None,
) -> Response:
    async with locks.hold(repo, session.id) as fresh:
        if not any(r.included for r in await repo.list_requirements(fresh.id)):
            raise AppError(ErrorCode.NO_INCLUDED_REQUIREMENTS)
        if body and body.restart:
            await runner.cancel(fresh.id)
            await repo.clear_ratings(fresh.id)
        await repo.requeue_failed(fresh.id)
        runner.start(fresh.id)
    return Response(status_code=HTTPStatus.ACCEPTED)


@router.get("")
async def evaluation_status(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
) -> EvaluationStatusOut:
    counts = Counter(r.status for r in await repo.list_resumes(session.id))
    return EvaluationStatusOut(
        running=runner.is_running(session.id),
        pending=counts[ResumeStatus.PENDING],
        processing=counts[ResumeStatus.PROCESSING],
        done=counts[ResumeStatus.DONE],
        failed=counts[ResumeStatus.FAILED],
    )
