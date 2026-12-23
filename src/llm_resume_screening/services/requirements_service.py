"""Requirements service; see specs/resume-screening-prototype/SPEC.md section 8.2."""

import asyncio
from collections import Counter

from llm_resume_screening.api.errors import AppError
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, Requirement, RequirementSource, Session
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.requirements_extractor import extract_requirements
from llm_resume_screening.storage.repository import NewRequirement, Repository


def _ensure_unlocked(session: Session) -> None:
    if session.requirements_approved:
        raise AppError(409, "requirements_locked", "Requirements are approved and can no longer change.")


def _clean_requirement_text(text: str, settings: Settings) -> str:
    stripped = text.strip()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    if not 1 <= len(stripped) <= limit:
        raise AppError(422, "invalid_requirement", f"Requirement text must be 1 to {limit} characters.")
    return stripped


def _ensure_room(requirements: list[Requirement], category: Category) -> None:
    included = sum(1 for r in requirements if r.included and r.category is category)
    if included >= CATEGORY_LIMITS[category]:
        raise AppError(
            409, "category_full", f"Category {category.value} already has {CATEGORY_LIMITS[category]} items."
        )


async def run_extraction(  # noqa: PLR0913 - signature fixed by SPEC 8.2
    repo: Repository,
    client: LlmProviderClient,
    runner: EvaluationRunner,
    session: Session,
    settings: Settings,
    *,
    replace: bool = False,
    sleep: Sleep = asyncio.sleep,
) -> list[Requirement]:
    if session.vacancy_text is None:
        raise AppError(409, "no_vacancy", "The session has no vacancy.")
    if session.requirements_approved and not replace:
        raise AppError(
            409, "requirements_approved", "Requirements are approved; confirm re-extraction to replace them."
        )
    extracted = await extract_requirements(client, session.vacancy_text, settings, sleep)
    seen: Counter[Category] = Counter()
    items = []
    for item in extracted:
        seen[item.category] += 1
        items.append(
            NewRequirement(
                category=item.category,
                text=item.text,
                quote=item.quote,
                quote_confirmed=item.quote_confirmed,
                source=RequirementSource.LLM,
                included=seen[item.category] <= CATEGORY_LIMITS[item.category],
            )
        )
    await runner.cancel(session.id)
    return await repo.replace_requirements(session.id, items)


async def add_requirement(
    repo: Repository, session: Session, category: Category, text: str, settings: Settings
) -> Requirement:
    _ensure_unlocked(session)
    stripped = _clean_requirement_text(text, settings)
    _ensure_room(await repo.list_requirements(session.id), category)
    item = NewRequirement(
        category=category,
        text=stripped,
        quote=None,
        quote_confirmed=None,
        source=RequirementSource.MANUAL,
        included=True,
    )
    return await repo.add_requirement(session.id, item)


async def update_requirement(  # noqa: PLR0913 - signature fixed by SPEC 8.2
    repo: Repository,
    session: Session,
    requirement_id: int,
    *,
    text: str | None,
    category: Category | None,
    included: bool | None,
    settings: Settings,
) -> Requirement:
    _ensure_unlocked(session)
    current = await repo.get_requirement(session.id, requirement_id)
    if current is None:
        raise AppError(404, "requirement_not_found", "Requirement not found.")
    updated = current.model_copy(
        update={
            "text": current.text
            if text is None or text.strip() == current.text
            else _clean_requirement_text(text, settings),
            "category": current.category if category is None else category,
            "included": current.included if included is None else included,
        }
    )
    if updated.included:
        others = [r for r in await repo.list_requirements(session.id) if r.id != current.id]
        _ensure_room(others, updated.category)
    return await repo.update_requirement(updated)


async def delete_requirement(repo: Repository, session: Session, requirement_id: int) -> None:
    _ensure_unlocked(session)
    if await repo.get_requirement(session.id, requirement_id) is None:
        raise AppError(404, "requirement_not_found", "Requirement not found.")
    await repo.delete_requirement(session.id, requirement_id)


async def approve_requirements(repo: Repository, session: Session, settings: Settings) -> None:  # noqa: ARG001 - SPEC 8.2
    _ensure_unlocked(session)
    if not any(r.included for r in await repo.list_requirements(session.id)):
        raise AppError(409, "no_included_requirements", "Include at least one requirement before approving.")
    await repo.set_requirements_approved(session.id, approved=True)
