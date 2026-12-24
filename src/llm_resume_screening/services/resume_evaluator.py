"""Resume evaluation; see specs/resume-screening-prototype/SPEC.md section 8.4."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic import ValidationError

from llm_resume_screening.config import LlmProfile, Settings
from llm_resume_screening.domain.models import Category, FrozenModel, RatingDraft, Requirement
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmError, LlmProviderClient, LlmRateLimitError, LlmRequest
from llm_resume_screening.llm.prompts import EvaluationProblem, build_evaluation_system, build_evaluation_user
from llm_resume_screening.llm.retry import Sleep, call_with_retries
from llm_resume_screening.llm.schemas import RatingItem, RatingsResponse, ratings_schema
from llm_resume_screening.text.quotes import quote_exists

RATINGS_SCHEMA_NAME = "ratings"
FAILED_MESSAGE = "The model did not return a valid rating and explanation for every requirement after retries."
QUOTE_PROBLEMS = {
    EvaluationProblem.QUOTE_MISSING,
    EvaluationProblem.QUOTE_TOO_LONG,
    EvaluationProblem.QUOTE_NOT_FOUND,
}

type Problems = tuple[EvaluationProblem, ...]


class EvaluationOutcome(FrozenModel):
    """Every usable rating, and why the others are missing."""

    ratings: list[RatingDraft]
    error: str | None
    rate_limited: bool


def send_order(requirements: Sequence[Requirement]) -> list[tuple[str, Requirement]]:
    categories = list(Category)
    ordered = sorted(requirements, key=lambda r: (categories.index(r.category), r.position))
    return [(f"R{index}", requirement) for index, requirement in enumerate(ordered, start=1)]


def _explanation_problems(item: RatingItem, settings: Settings) -> Problems:
    limit = allowed_chars(settings.max_explanation_chars, settings.length_tolerance_percent)
    return (EvaluationProblem.EXPLANATION_INVALID,) if not item.explanation or len(item.explanation) > limit else ()


def _quote_problems(item: RatingItem, resume_text: str, settings: Settings) -> Problems:
    if item.rating == 0:
        return ()
    if not item.quote:
        return (EvaluationProblem.QUOTE_MISSING,)
    if len(item.quote) > allowed_chars(settings.max_quote_chars, settings.length_tolerance_percent):
        return (EvaluationProblem.QUOTE_TOO_LONG,)
    return () if quote_exists(item.quote, resume_text) else (EvaluationProblem.QUOTE_NOT_FOUND,)


def _classify(item: RatingItem | None, resume_text: str, settings: Settings) -> Problems:
    if item is None:
        return (EvaluationProblem.MISSING,)
    return (*_explanation_problems(item, settings), *_quote_problems(item, resume_text, settings))


def _first_items(response: RatingsResponse) -> dict[str, RatingItem]:
    """First item per id, stripped; later duplicates are ignored."""
    items: dict[str, RatingItem] = {}
    for item in response.ratings:
        quote = item.quote.strip() if item.quote is not None else None
        stripped = item.model_copy(update={"explanation": item.explanation.strip(), "quote": quote})
        items.setdefault(item.requirement_id, stripped)
    return items


@dataclass(frozen=True, slots=True)
class _Context:
    client: LlmProviderClient
    resume_text: str
    settings: Settings
    profile: LlmProfile
    sleep: Sleep


@dataclass(slots=True)
class _Progress:
    """Accepted items, the last usable item per id, pending ids' problems and the LLM error."""

    accepted: dict[str, RatingItem] = field(default_factory=dict)
    last_item: dict[str, RatingItem] = field(default_factory=dict)
    problems: dict[str, Problems] = field(default_factory=dict)
    failure: LlmError | None = None

    def absorb(self, pending: list[tuple[str, Requirement]], items: dict[str, RatingItem], ctx: _Context) -> None:
        self.problems = {}
        for llm_id, _ in pending:
            item = items.get(llm_id)
            if item is not None and item.explanation:
                self.last_item[llm_id] = item
            if found := _classify(item, ctx.resume_text, ctx.settings):
                self.problems[llm_id] = found
            else:
                self.accepted[llm_id] = items[llm_id]


async def _request_ratings(
    ctx: _Context, pending: list[tuple[str, Requirement]], problems: dict[str, Problems]
) -> dict[str, RatingItem] | None:
    """One request for the pending ids; None when the response is structurally invalid."""
    request = LlmRequest(
        system=build_evaluation_system(ctx.settings),
        user=build_evaluation_user(pending, ctx.resume_text, ctx.settings, problems),
        schema_name=RATINGS_SCHEMA_NAME,
        schema=ratings_schema([llm_id for llm_id, _ in pending]),
    )
    raw = await call_with_retries(ctx.client, request, ctx.profile, ctx.sleep)
    try:
        return _first_items(RatingsResponse.model_validate_json(raw))
    except (json.JSONDecodeError, ValidationError):
        return None


def _draft(requirement: Requirement, item: RatingItem, *, confirmed: bool) -> RatingDraft:
    return RatingDraft(
        requirement_id=requirement.id,
        rating=item.rating,
        explanation=item.explanation,
        quote=(item.quote or None) if item.rating else None,
        evidence_confirmed=confirmed or item.rating == 0,
    )


async def _collect(ctx: _Context, ordered: list[tuple[str, Requirement]]) -> _Progress:
    progress = _Progress()
    pending = ordered
    for _ in range(1 + ctx.profile.validation_retries):
        if not pending:
            break
        try:
            items = await _request_ratings(ctx, pending, progress.problems)
        except LlmError as error:  # what was collected so far is still used
            progress.failure = error
            break
        if items is not None:
            progress.absorb(pending, items, ctx)
            pending = [entry for entry in pending if entry[0] in progress.problems]
    return progress


def _final_draft(llm_id: str, requirement: Requirement, progress: _Progress, ctx: _Context) -> RatingDraft | None:
    """The accepted item, else the last usable one as is; None when the id has neither."""
    if llm_id in progress.accepted:
        return _draft(requirement, progress.accepted[llm_id], confirmed=True)
    if (item := progress.last_item.get(llm_id)) is None:
        return None
    problems = _classify(item, ctx.resume_text, ctx.settings)
    return _draft(requirement, item, confirmed=not QUOTE_PROBLEMS & set(problems))


def _error_message(failure: LlmError | None) -> str:
    if failure is None:
        return FAILED_MESSAGE
    if isinstance(failure, LlmRateLimitError):
        return str(failure)
    return f"Provider error: {failure}"


def _assemble(ordered: list[tuple[str, Requirement]], progress: _Progress, ctx: _Context) -> EvaluationOutcome:
    drafts = [
        draft
        for llm_id, requirement in ordered
        if (draft := _final_draft(llm_id, requirement, progress, ctx)) is not None
    ]
    return EvaluationOutcome(
        ratings=drafts,
        error=None if len(drafts) == len(ordered) else _error_message(progress.failure),
        rate_limited=isinstance(progress.failure, LlmRateLimitError),
    )


async def evaluate_resume(
    client: LlmProviderClient,
    requirements: Sequence[Requirement],
    resume_text: str,
    settings: Settings,
    sleep: Sleep = asyncio.sleep,
) -> EvaluationOutcome:
    ordered = send_order(requirements)
    ctx = _Context(client, resume_text, settings, settings.evaluation_llm, sleep)
    return _assemble(ordered, await _collect(ctx, ordered), ctx)
