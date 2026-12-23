"""Requirements routes; see specs/resume-screening-prototype/SPEC.md sections 8.2 and 10."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_extraction_client,
    get_repository,
    get_runner,
)
from llm_resume_screening.api.schemas import (
    ExtractRequest,
    RequirementIn,
    RequirementOut,
    RequirementPatch,
    RequirementsOut,
)
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Requirement, Session
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.services import requirements_service
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/requirements")


def _to_out(requirement: Requirement, settings: Settings) -> RequirementOut:
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    return RequirementOut(**requirement.model_dump(exclude={"session_id"}), text_too_long=len(requirement.text) > limit)


def _to_list_out(requirements: list[Requirement], *, approved: bool, settings: Settings) -> RequirementsOut:
    return RequirementsOut(
        items=[_to_out(r, settings) for r in requirements],
        limits=dict(CATEGORY_LIMITS),
        approved=approved,
    )


@router.post("/extract")
async def extract_requirements(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    client: Annotated[LlmProviderClient, Depends(get_extraction_client)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    body: ExtractRequest | None = None,
) -> RequirementsOut:
    replace = body.replace if body else False
    requirements = await requirements_service.run_extraction(repo, client, runner, session, settings, replace=replace)
    return _to_list_out(requirements, approved=False, settings=settings)


@router.get("")
async def list_requirements(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RequirementsOut:
    return _to_list_out(
        await repo.list_requirements(session.id), approved=session.requirements_approved, settings=settings
    )


@router.post("", status_code=201)
async def add_requirement(
    body: RequirementIn,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RequirementOut:
    created = await requirements_service.add_requirement(repo, session, body.category, body.text, settings)
    return _to_out(created, settings)


@router.patch("/{requirement_id}")
async def update_requirement(
    requirement_id: int,
    body: RequirementPatch,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RequirementOut:
    updated = await requirements_service.update_requirement(
        repo, session, requirement_id, text=body.text, category=body.category, included=body.included, settings=settings
    )
    return _to_out(updated, settings)


@router.delete("/{requirement_id}", status_code=204)
async def delete_requirement(
    requirement_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
) -> Response:
    await requirements_service.delete_requirement(repo, session, requirement_id)
    return Response(status_code=204)


@router.post("/approve", status_code=204)
async def approve_requirements(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Response:
    await requirements_service.approve_requirements(repo, session, settings)
    return Response(status_code=204)
