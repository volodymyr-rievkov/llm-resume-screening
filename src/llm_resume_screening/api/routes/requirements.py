"""Requirements routes; see specs/resume-screening-prototype/SPEC.md sections 8.2 and 10."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_extraction_client,
    get_repository,
    get_runner,
    get_session_locks,
)
from llm_resume_screening.api.schemas import (
    ExtractRequest,
    RequirementIn,
    RequirementOut,
    RequirementPatch,
    RequirementsOut,
)
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.services import requirements_service
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/requirements")


@router.post("/extract")
async def extract_requirements(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    client: Annotated[LlmProviderClient, Depends(get_extraction_client)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
    body: ExtractRequest | None = None,
) -> RequirementsOut:
    replace = body.replace if body else False
    async with locks.hold(repo, session.id) as fresh:
        requirements = await requirements_service.run_extraction(repo, client, runner, fresh, settings, replace=replace)
    return RequirementsOut.from_domain(requirements, approved=False, settings=settings)


@router.get("")
async def list_requirements(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RequirementsOut:
    return RequirementsOut.from_domain(
        await repo.list_requirements(session.id), approved=session.requirements_approved, settings=settings
    )


@router.post("", status_code=HTTPStatus.CREATED)
async def add_requirement(
    body: RequirementIn,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementOut:
    async with locks.hold(repo, session.id) as fresh:
        created = await requirements_service.add_requirement(repo, fresh, body.category, body.text, settings)
    return RequirementOut.from_domain(created, settings)


@router.patch("/{requirement_id}")
async def update_requirement(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    requirement_id: int,
    body: RequirementPatch,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementOut:
    async with locks.hold(repo, session.id) as fresh:
        updated = await requirements_service.update_requirement(
            repo,
            fresh,
            requirement_id,
            text=body.text,
            category=body.category,
            included=body.included,
            settings=settings,
        )
    return RequirementOut.from_domain(updated, settings)


@router.delete("/{requirement_id}", status_code=HTTPStatus.NO_CONTENT)
async def delete_requirement(
    requirement_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> Response:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.delete_requirement(repo, fresh, requirement_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post("/approve", status_code=HTTPStatus.NO_CONTENT)
async def approve_requirements(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> Response:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.approve_requirements(repo, fresh, settings)
    return Response(status_code=HTTPStatus.NO_CONTENT)
