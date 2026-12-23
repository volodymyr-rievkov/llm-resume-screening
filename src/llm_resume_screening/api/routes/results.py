"""Results routes; see specs/resume-screening-prototype/SPEC.md sections 8.6, 8.7 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import get_active_session, get_evaluation_client, get_repository
from llm_resume_screening.domain.models import Session
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.services.csv_export import results_to_csv
from llm_resume_screening.services.results_service import Results, build_results
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/results")


@router.get("")
async def get_results(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    client: Annotated[LlmProviderClient, Depends(get_evaluation_client)],
) -> Results:
    return await build_results(repo, session, client.model)


@router.get(".csv")
async def get_results_csv(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    client: Annotated[LlmProviderClient, Depends(get_evaluation_client)],
) -> Response:
    results = await build_results(repo, session, client.model)
    return Response(
        content=results_to_csv(results).encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="results.csv"'},
    )
