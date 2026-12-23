"""Evaluation routes; see specs/resume-screening-prototype/SPEC.md sections 8.5 and 10."""

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import get_active_session, get_repository, get_runner
from llm_resume_screening.api.errors import AppError
from llm_resume_screening.api.schemas import EvaluationStatusOut
from llm_resume_screening.domain.models import ResumeStatus, Session
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/evaluation")


@router.post("", status_code=202)
async def start_evaluation(
    session: Annotated[Session, Depends(get_active_session)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
) -> Response:
    if not session.requirements_approved:
        raise AppError(409, "requirements_not_approved", "Approve the requirements before evaluating.")
    runner.start(session.id)
    return Response(status_code=202)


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
