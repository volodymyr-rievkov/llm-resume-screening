"""Resume evaluation; see specs/resume-screening-prototype/SPEC.md section 8.4."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic import ValidationError

from llm_resume_screening.config import LlmProfile, Settings
from llm_resume_screening.domain.models import Category, RatingDraft, Requirement
from llm_resume_screening.domain.rules import allowed_chars
from llm_resume_screening.llm.client import LlmProviderClient, LlmProviderError, LlmRateLimitError, LlmRequest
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


class EvaluationFailedError(Exception):
    """The evaluation failed; the message is shown to the recruiter."""


class EvaluationRateLimitedError(EvaluationFailedError):
    """The provider rate limit stopped the evaluation; lets the runner stop the batch."""


def _send_order(requirements: Sequence[Requirement]) -> list[tuple[str, Requirement]]:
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
class _Outcome:
    """Accepted items, the last item seen per id and the problems of the ids still pending."""

    accepted: dict[str, RatingItem] = field(default_factory=dict)
    last_item: dict[str, RatingItem] = field(default_factory=dict)
    problems: dict[str, Problems] = field(default_factory=dict)

    def absorb(self, pending: list[tuple[str, Requirement]], items: dict[str, RatingItem], ctx: _Context) -> None:
        self.problems = {}
        for llm_id, _ in pending:
            item = items.get(llm_id)
            if item is not None:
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


async def _collect(ctx: _Context, ordered: list[tuple[str, Requirement]]) -> _Outcome:
    outcome = _Outcome()
    pending = ordered
    for _ in range(1 + ctx.profile.validation_retries):
        if not pending:
            break
        if (items := await _request_ratings(ctx, pending, outcome.problems)) is not None:
            outcome.absorb(pending, items, ctx)
            pending = [entry for entry in pending if entry[0] in outcome.problems]
    return outcome


def _fallback_draft(requirement: Requirement, item: RatingItem | None, ctx: _Context) -> RatingDraft:
    """Accept the last item seen for an id that never passed; fatal when it has none or no explanation."""
    if item is None or not item.explanation:
        raise EvaluationFailedError(FAILED_MESSAGE)
    problems = _classify(item, ctx.resume_text, ctx.settings)
    return _draft(requirement, item, confirmed=not QUOTE_PROBLEMS & set(problems))


def _assemble(ordered: list[tuple[str, Requirement]], outcome: _Outcome, ctx: _Context) -> list[RatingDraft]:
    return [
        _draft(requirement, outcome.accepted[llm_id], confirmed=True)
        if llm_id in outcome.accepted
        else _fallback_draft(requirement, outcome.last_item.get(llm_id), ctx)
        for llm_id, requirement in ordered
    ]


def _provider_failure(error: LlmProviderError) -> EvaluationFailedError:
    return EvaluationFailedError(f"Provider error: {error}")


async def evaluate_resume(
    client: LlmProviderClient,
    requirements: Sequence[Requirement],
    resume_text: str,
    settings: Settings,
    sleep: Sleep = asyncio.sleep,
) -> list[RatingDraft]:
    ordered = _send_order(requirements)
    ctx = _Context(client, resume_text, settings, settings.evaluation_llm, sleep)
    try:
        outcome = await _collect(ctx, ordered)
    except LlmRateLimitError as error:
        raise EvaluationRateLimitedError(str(error)) from error
    except LlmProviderError as error:
        raise _provider_failure(error) from error
    return _assemble(ordered, outcome, ctx)
