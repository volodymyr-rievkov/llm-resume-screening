"""Results routes; see docs/specs/resume-screening-prototype/SPEC.md sections 8.6, 8.7 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import get_active_session, get_repository
from llm_resume_screening.domain.models import Session
from llm_resume_screening.services.csv_export import results_to_csv
from llm_resume_screening.services.results_service import Results, build_results
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/results")


@router.get("")
async def get_results(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> Results:
    return await build_results(repo, session)


@router.get(".csv")
async def get_results_csv(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> Response:
    results = await build_results(repo, session)
    return Response(
        content=results_to_csv(results).encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="results.csv"'},
    )
