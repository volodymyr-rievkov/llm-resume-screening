from datetime import UTC, datetime
from typing import Any

from polyfactory import Use
from polyfactory.factories.pydantic_factory import ModelFactory

from llm_resume_screening.domain.models import (
    Rating,
    RatingDraft,
    Requirement,
    Resume,
    ResumeStatus,
    Session,
)
from llm_resume_screening.services.resume_evaluator import EvaluationOutcome
from llm_resume_screening.storage.repository import NewRequirement, NewResume

FIXED_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _normalize_rating_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Rating 0 carries no quote and is always confirmed."""
    if kwargs.get("rating") == 0:
        kwargs.setdefault("quote", None)
        kwargs.setdefault("evidence_confirmed", True)
    return kwargs


class SessionFactory(ModelFactory[Session]):
    __model__ = Session

    created_at = FIXED_TIME
    last_activity_at = FIXED_TIME
    vacancy_name = None


class RequirementFactory(ModelFactory[Requirement]):
    __model__ = Requirement


class ResumeFactory(ModelFactory[Resume]):
    __model__ = Resume

    created_at = FIXED_TIME
    shortened = False


class RatingFactory(ModelFactory[Rating]):
    __model__ = Rating

    rating = 2
    quote = "exact quote"
    evidence_confirmed = True

    @classmethod
    def build(cls, factory_use_construct: bool = False, **kwargs: Any) -> Rating:
        return super().build(factory_use_construct, **_normalize_rating_kwargs(kwargs))


class RatingDraftFactory(ModelFactory[RatingDraft]):
    __model__ = RatingDraft

    rating = 2
    quote = "exact quote"
    evidence_confirmed = True

    @classmethod
    def build(cls, factory_use_construct: bool = False, **kwargs: Any) -> RatingDraft:
        return super().build(factory_use_construct, **_normalize_rating_kwargs(kwargs))


class EvaluationOutcomeFactory(ModelFactory[EvaluationOutcome]):
    """A successful outcome unless overridden."""

    __model__ = EvaluationOutcome

    ratings = Use(RatingDraftFactory.batch, size=2)
    error = None
    rate_limited = False


class NewRequirementFactory(ModelFactory[NewRequirement]):
    __model__ = NewRequirement


class NewResumeFactory(ModelFactory[NewResume]):
    __model__ = NewResume

    status = ResumeStatus.PENDING
    error = None
    model = None
    shortened = False
