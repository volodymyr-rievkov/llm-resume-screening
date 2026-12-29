"""Requirements routes; see specs/resume-screening-prototype/SPEC.md sections 8.2 and 10."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends

from llm_resume_screening.api.dependencies import (
    get_active_session,
    get_app_settings,
    get_extraction_client,
    get_extraction_registry,
    get_repository,
    get_runner,
    get_session_locks,
)
from llm_resume_screening.api.schemas import (
    ExtractRequest,
    RequirementIn,
    RequirementPatch,
    RequirementsOut,
)
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.services import requirements_service
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.extraction_registry import ExtractionRegistry
from llm_resume_screening.services.requirements_service import RequirementsOrder
from llm_resume_screening.services.session_locks import SessionLocks
from llm_resume_screening.storage.repository import Repository

router = APIRouter(prefix="/sessions/{session_id}/requirements")


async def _current(repo: Repository, session: Session, settings: Settings) -> RequirementsOut:
    """The whole list: one change can alter other requirements."""
    requirements = await repo.list_requirements(session.id)
    unrated_ids = await repo.list_unrated_requirement_ids(session.id)
    return RequirementsOut.from_domain(requirements, unrated_ids, settings, session.vacancy_text or "")


@router.post("/extract")
async def extract_requirements(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    client: Annotated[LlmProviderClient, Depends(get_extraction_client)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
    registry: Annotated[ExtractionRegistry, Depends(get_extraction_registry)],
    body: ExtractRequest | None = None,
) -> RequirementsOut:
    replace = body.replace if body else False

    async def extract() -> RequirementsOut:
        async with locks.hold(repo, session.id) as fresh:
            await requirements_service.run_extraction(repo, client, runner, fresh, settings, replace=replace)
            return await _current(repo, fresh, settings)

    return await registry.run(session.id, extract())


@router.get("")
async def list_requirements(
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RequirementsOut:
    return await _current(repo, session, settings)


@router.post("", status_code=HTTPStatus.CREATED)
async def add_requirement(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    body: RequirementIn,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementsOut:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.add_requirement(repo, runner, fresh, body.category, body.text, settings)
        return await _current(repo, fresh, settings)


@router.put("/order")
async def reorder_requirements(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    body: RequirementsOrder,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementsOut:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.reorder_requirements(repo, runner, fresh, body)
        return await _current(repo, fresh, settings)


@router.patch("/{requirement_id}")
async def update_requirement(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    requirement_id: int,
    body: RequirementPatch,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementsOut:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.update_requirement(repo, runner, fresh, requirement_id, body.text, settings)
        return await _current(repo, fresh, settings)


@router.delete("/{requirement_id}")
async def delete_requirement(  # noqa: PLR0913, PLR0917 - one dependency per collaborator
    requirement_id: int,
    session: Annotated[Session, Depends(get_active_session)],
    repo: Annotated[Repository, Depends(get_repository)],
    runner: Annotated[EvaluationRunner, Depends(get_runner)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    locks: Annotated[SessionLocks, Depends(get_session_locks)],
) -> RequirementsOut:
    async with locks.hold(repo, session.id) as fresh:
        await requirements_service.delete_requirement(repo, runner, fresh, requirement_id)
        return await _current(repo, fresh, settings)
