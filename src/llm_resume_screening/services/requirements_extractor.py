"""Requirement extraction; see specs/resume-screening-prototype/SPEC.md section 8.1."""

import asyncio
import json
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, ValidationError

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmError, LlmProviderClient, LlmRequest
from llm_resume_screening.llm.prompts import (
    ExtractionProblem,
    RepairPromptItem,
    build_extraction_system,
    build_extraction_user,
    build_repair_user,
)
from llm_resume_screening.llm.retry import Sleep, call_with_retries
from llm_resume_screening.llm.schemas import (
    ExtractionResponse,
    RepairResponse,
    repair_schema,
    requirements_schema,
)
from llm_resume_screening.text.quotes import quote_exists

EXTRACTION_SCHEMA_NAME = "requirements"
REPAIR_SCHEMA_NAME = "requirement_fixes"
EXTRACTION_FAILED_MESSAGE = "The model did not return a valid requirements list after retries."


class ExtractedRequirement(BaseModel):
    model_config = ConfigDict(frozen=True)

    category: Category
    text: str
    quote: str | None
    quote_confirmed: bool


class ExtractionFailedError(Exception):
    """No structurally valid extraction within the attempts."""


@dataclass(frozen=True, slots=True)
class _Candidate:
    llm_id: str
    category: Category
    text: str
    quote: str
    problems: tuple[ExtractionProblem, ...]


def _classify(text: str, quote: str, vacancy_text: str, settings: Settings) -> tuple[ExtractionProblem, ...]:
    problems: list[ExtractionProblem] = []
    if not text or len(text) > allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent):
        problems.append(ExtractionProblem.TEXT_INVALID)
    if len(quote) > allowed_chars(settings.max_quote_chars, settings.length_tolerance_percent):
        problems.append(ExtractionProblem.QUOTE_TOO_LONG)
    elif not quote_exists(quote, vacancy_text):
        problems.append(ExtractionProblem.QUOTE_NOT_FOUND)
    return tuple(problems)


def _candidate(
    identity: tuple[str, Category], text: str, quote: str, vacancy_text: str, settings: Settings
) -> _Candidate:
    text, quote = text.strip(), quote.strip()
    return _Candidate(*identity, text, quote, _classify(text, quote, vacancy_text, settings))


async def _extract_once(
    client: LlmProviderClient, vacancy_text: str, settings: Settings, attempts: int, sleep: Sleep
) -> tuple[list[_Candidate], int]:
    """Request until a structurally valid response arrives; return the items and the attempts used."""
    request = LlmRequest(
        system=build_extraction_system(settings),
        user=build_extraction_user(vacancy_text),
        schema_name=EXTRACTION_SCHEMA_NAME,
        schema=requirements_schema(),
    )
    for used in range(1, attempts + 1):
        raw = await call_with_retries(client, request, settings.extraction_llm, sleep)
        try:
            response = ExtractionResponse.model_validate_json(raw)
        except (json.JSONDecodeError, ValidationError):
            continue
        flattened = [(category, item) for category in Category for item in getattr(response, category.value)]
        if not flattened:
            continue
        items = [
            _candidate((f"R{index}", category), item.text, item.quote, vacancy_text, settings)
            for index, (category, item) in enumerate(flattened, start=1)
        ]
        return items, used
    raise ExtractionFailedError(EXTRACTION_FAILED_MESSAGE)


async def _repair_once(
    client: LlmProviderClient,
    broken: list[_Candidate],
    vacancy_text: str,
    settings: Settings,
    sleep: Sleep,
) -> dict[str, _Candidate]:
    """One repair request; return the usable fixes keyed by id (empty if the response is invalid)."""
    prompt_items = [RepairPromptItem(c.llm_id, c.category, c.text, c.quote, c.problems) for c in broken]
    request = LlmRequest(
        system=build_extraction_system(settings),
        user=build_repair_user(prompt_items, vacancy_text, settings),
        schema_name=REPAIR_SCHEMA_NAME,
        schema=repair_schema([c.llm_id for c in broken]),
    )
    raw = await call_with_retries(client, request, settings.extraction_llm, sleep)
    try:
        response = RepairResponse.model_validate_json(raw)
    except (json.JSONDecodeError, ValidationError):
        return {}
    by_id = {c.llm_id: c for c in broken}
    fixed: dict[str, _Candidate] = {}
    for fix in response.fixes:
        if fix.requirement_id in by_id and fix.requirement_id not in fixed and fix.text.strip():
            original = by_id[fix.requirement_id]
            fixed[fix.requirement_id] = _candidate(
                (original.llm_id, original.category), fix.text, fix.quote, vacancy_text, settings
            )
    return fixed


def _finalize(candidates: list[_Candidate], vacancy_text: str) -> list[ExtractedRequirement]:
    return [
        ExtractedRequirement(
            category=c.category,
            text=c.text,
            quote=c.quote or None,
            quote_confirmed=quote_exists(c.quote, vacancy_text),
        )
        for c in candidates
        if c.text
    ]


async def extract_requirements(
    client: LlmProviderClient,
    vacancy_text: str,
    settings: Settings,
    sleep: Sleep = asyncio.sleep,
) -> list[ExtractedRequirement]:
    attempts = 1 + settings.extraction_llm.validation_retries
    candidates, used = await _extract_once(client, vacancy_text, settings, attempts, sleep)
    while used < attempts and (broken := [c for c in candidates if c.problems]):
        used += 1
        try:
            fixed = await _repair_once(client, broken, vacancy_text, settings, sleep)
        except LlmError:  # the valid extraction is not lost to a failed follow-up
            break
        candidates = [fixed.get(c.llm_id, c) for c in candidates]
    requirements = _finalize(candidates, vacancy_text)
    if not requirements:
        raise ExtractionFailedError(EXTRACTION_FAILED_MESSAGE)
    return requirements
