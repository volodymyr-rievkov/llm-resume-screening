"""Requirements service; see specs/resume-screening-prototype/SPEC.md section 8.2."""

import asyncio

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, FrozenModel, RequirementSource, Session
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.requirements_extractor import extract_requirements
from llm_resume_screening.storage.repository import NewRequirement, Repository


def _clean_requirement_text(text: str, settings: Settings) -> str:
    stripped = text.strip()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    if not 1 <= len(stripped) <= limit:
        raise AppError(ErrorCode.INVALID_REQUIREMENT, f"Requirement text must be 1 to {limit} characters.")
    return stripped


class RequirementsOrder(FrozenModel):
    """Requirement ids of each category, in order."""

    critical: list[int]
    must_have: list[int]
    nice_to_have: list[int]


async def run_extraction(  # noqa: PLR0913 - signature fixed by SPEC 8.2
    repo: Repository,
    client: LlmProviderClient,
    runner: EvaluationRunner,
    session: Session,
    settings: Settings,
    *,
    replace: bool = False,
    sleep: Sleep = asyncio.sleep,
) -> None:
    if session.vacancy_text is None:
        raise AppError(ErrorCode.NO_VACANCY)
    if not replace and await repo.list_requirements(session.id):
        raise AppError(ErrorCode.REQUIREMENTS_EXIST)
    extracted = await extract_requirements(client, session.vacancy_text, settings, sleep)
    items = [
        NewRequirement(
            category=item.category,
            text=item.text,
            quote=item.quote,
            quote_confirmed=item.quote_confirmed,
            source=RequirementSource.LLM,
        )
        for item in extracted
    ]
    await runner.cancel(session.id)
    await repo.replace_requirements(session.id, items)


async def add_requirement(  # noqa: PLR0913, PLR0917 - signature fixed by SPEC 8.2
    repo: Repository,
    runner: EvaluationRunner,
    session: Session,
    category: Category,
    text: str,
    settings: Settings,
) -> None:
    item = NewRequirement(
        category=category,
        text=_clean_requirement_text(text, settings),
        quote=None,
        quote_confirmed=None,
        source=RequirementSource.MANUAL,
    )
    await runner.cancel(session.id)  # workers hold a snapshot of the requirements
    await repo.add_requirement(session.id, item)


async def update_requirement(  # noqa: PLR0913, PLR0917 - signature fixed by SPEC 8.2
    repo: Repository,
    runner: EvaluationRunner,
    session: Session,
    requirement_id: int,
    text: str,
    settings: Settings,
) -> None:
    current = await repo.get_requirement(session.id, requirement_id)
    if current is None:
        raise AppError(ErrorCode.REQUIREMENT_NOT_FOUND)
    if text.strip() == current.text:
        return
    cleaned = _clean_requirement_text(text, settings)
    await runner.cancel(session.id)
    await repo.update_requirement_text(session.id, requirement_id, cleaned)


async def reorder_requirements(
    repo: Repository, runner: EvaluationRunner, session: Session, order: RequirementsOrder
) -> None:
    requirements = await repo.list_requirements(session.id)
    lists = {
        Category.CRITICAL: order.critical,
        Category.MUST_HAVE: order.must_have,
        Category.NICE_TO_HAVE: order.nice_to_have,
    }
    new = [(category, requirement_id) for category, ids in lists.items() for requirement_id in ids]
    if sorted(requirement_id for _, requirement_id in new) != sorted(r.id for r in requirements):
        raise AppError(ErrorCode.REQUIREMENTS_CHANGED)
    if all(ids == [r.id for r in requirements if r.category is category] for category, ids in lists.items()):
        return
    await runner.cancel(session.id)
    await repo.reorder_requirements(session.id, new)


async def delete_requirement(repo: Repository, runner: EvaluationRunner, session: Session, requirement_id: int) -> None:
    ids = [r.id for r in await repo.list_requirements(session.id)]
    if requirement_id not in ids:
        raise AppError(ErrorCode.REQUIREMENT_NOT_FOUND)
    if len(ids) == 1:
        raise AppError(ErrorCode.LAST_REQUIREMENT)
    await runner.cancel(session.id)
    await repo.delete_requirement(session.id, requirement_id)
