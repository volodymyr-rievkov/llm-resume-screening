import pytest
from pydantic import ValidationError

from llm_resume_screening.domain.models import (
    Category,
    Group,
    Rating,
    RatingDraft,
    RequirementSource,
    ResumeStatus,
)
from tests.shared.factories.domain import (
    RatingDraftFactory,
    RatingFactory,
    RequirementFactory,
    ResumeFactory,
    SessionFactory,
)


@pytest.mark.parametrize(
    ("member", "value"),
    [
        (Category.CRITICAL, "critical"),
        (Category.MUST_HAVE, "must_have"),
        (Category.NICE_TO_HAVE, "nice_to_have"),
        (RequirementSource.LLM, "llm"),
        (RequirementSource.MANUAL, "manual"),
        (ResumeStatus.PENDING, "pending"),
        (ResumeStatus.PROCESSING, "processing"),
        (ResumeStatus.DONE, "done"),
        (ResumeStatus.FAILED, "failed"),
        (Group.ALL_CRITICAL_MET, "all_critical_met"),
        (Group.CRITICAL_PARTLY_MET, "critical_partly_met"),
        (Group.CRITICAL_NOT_FOUND, "critical_not_found"),
    ],
)
def test_enum_values(member, value):
    assert member == value


@pytest.mark.parametrize(
    ("factory", "field", "new_value"),
    [
        (SessionFactory, "vacancy_text", "x"),
        (RequirementFactory, "text", "x"),
        (ResumeFactory, "text", "x"),
        (RatingFactory, "explanation", "x"),
        (RatingDraftFactory, "explanation", "x"),
    ],
)
def test_models_are_frozen(factory, field, new_value):
    model = factory.build()

    with pytest.raises(ValidationError):
        setattr(model, field, new_value)


@pytest.mark.parametrize("rating", [3, -1])
def test_rating_rejects_out_of_range(rating):
    with pytest.raises(ValidationError):
        RatingFactory.build(rating=rating)


@pytest.mark.parametrize("rating", [3, -1])
def test_rating_draft_rejects_out_of_range(rating):
    with pytest.raises(ValidationError):
        RatingDraftFactory.build(rating=rating)


def test_factory_rating_zero_has_no_quote():
    draft = RatingDraftFactory.build(rating=0)

    assert isinstance(draft, RatingDraft)
    assert draft.quote is None
    assert draft.evidence_confirmed is True


def test_factory_rating_nonzero_keeps_a_quote():
    draft = RatingDraftFactory.build(rating=2)

    assert draft.quote is not None


def test_rating_factory_zero_has_no_quote():
    rating = RatingFactory.build(rating=0)

    assert rating.quote is None
    assert rating.evidence_confirmed is True


def test_rating_extends_rating_draft():
    assert issubclass(Rating, RatingDraft)
    assert set(Rating.model_fields) == set(RatingDraft.model_fields) | {"resume_id"}
