from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from llm_resume_screening.api.schemas import (
    RequirementIn,
    RequirementOut,
    RequirementPatch,
    RequirementsOut,
    ResumeIn,
    ResumeOut,
    VacancyIn,
    VacancyNameIn,
)
from llm_resume_screening.domain.models import Category, ResumeStatus
from llm_resume_screening.domain.rules import allowed_chars
from tests.shared.factories.domain import RequirementFactory, ResumeFactory
from tests.shared.factories.settings import SettingsFactory

RAW = "a\ud800b"
CLEAN = "a\ufffdb"


@pytest.mark.parametrize(
    ("model", "field", "others"),
    [
        (VacancyIn, "text", {}),
        (VacancyIn, "name", {"text": "t"}),
        (VacancyNameIn, "name", {}),
        (RequirementIn, "text", {"category": Category.CRITICAL}),
        (RequirementPatch, "text", {}),
        (ResumeIn, "filename", {"text": "t"}),
        (ResumeIn, "text", {"filename": "f"}),
    ],
)
def test_request_text_fields_replace_lone_surrogates(
    model: type[BaseModel], field: str, others: dict[str, Any]
) -> None:
    assert getattr(model(**{field: RAW}, **others), field) == CLEAN


def test_requirement_patch_requires_the_text() -> None:
    with pytest.raises(ValidationError):
        RequirementPatch.model_validate({})


@pytest.mark.parametrize("rated", [True, False])
def test_requirement_out_from_domain_carries_rated(rated: bool) -> None:
    out = RequirementOut.from_domain(RequirementFactory.build(), SettingsFactory.build(), "", rated=rated)

    assert out.rated is rated


@pytest.mark.parametrize(("extra", "too_long"), [(0, False), (1, True)])
def test_requirement_out_from_domain_drops_session_and_flags_over_long_text(extra: int, too_long: bool) -> None:
    settings = SettingsFactory.build()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    requirement = RequirementFactory.build(text="x" * (limit + extra))

    out = RequirementOut.from_domain(requirement, settings, "", rated=True)

    assert out.model_dump() == {
        **requirement.model_dump(exclude={"session_id"}),
        "text_too_long": too_long,
        "rated": True,
        "quote_place": None,
    }


@pytest.mark.parametrize(
    ("quote", "confirmed", "place"),
    [
        pytest.param("Python experience", True, (8, 25), id="confirmed"),
        pytest.param("Python experience", False, None, id="unconfirmed"),
        pytest.param(None, None, None, id="manual"),
        pytest.param("Java", True, None, id="not_in_the_vacancy"),
    ],
)
def test_requirement_out_has_the_place_of_a_confirmed_quote(
    quote: str | None, confirmed: bool | None, place: tuple[int, int] | None
) -> None:
    requirement = RequirementFactory.build(quote=quote, quote_confirmed=confirmed)

    out = RequirementOut.from_domain(
        requirement, SettingsFactory.build(), "\U0001f600 Need:\nPython\nexperience", rated=True
    )

    assert (out.quote_place and (out.quote_place.start, out.quote_place.end)) == place


@pytest.mark.parametrize("count", [0, 2])
def test_requirements_out_from_domain(count: int) -> None:
    settings = SettingsFactory.build()
    vacancy_text = "We need Python"
    requirements = [RequirementFactory.build(id=i, quote="Python", quote_confirmed=True) for i in range(count)]

    out = RequirementsOut.from_domain(requirements, {1}, settings, vacancy_text)

    assert out.items == [RequirementOut.from_domain(r, settings, vacancy_text, rated=r.id != 1) for r in requirements]
    assert all(item.quote_place for item in out.items)
    assert out.model_dump().keys() == {"items"}


@pytest.mark.parametrize(("status", "error"), [(ResumeStatus.DONE, None), (ResumeStatus.FAILED, "boom")])
def test_resume_out_from_domain_counts_text_chars(status: ResumeStatus, error: str | None) -> None:
    resume = ResumeFactory.build(status=status, error=error)

    out = ResumeOut.from_domain(resume)

    assert out.model_dump() == {
        "id": resume.id,
        "filename": resume.filename,
        "char_count": len(resume.text),
        "shortened": False,
        "status": status,
        "error": error,
    }


def test_resume_in_is_not_shortened_by_default() -> None:
    assert ResumeIn(filename="f", text="t").shortened is False


@pytest.mark.parametrize("shortened", [True, False])
def test_resume_out_reports_shortened(shortened: bool) -> None:
    assert ResumeOut.from_domain(ResumeFactory.build(shortened=shortened)).shortened is shortened
