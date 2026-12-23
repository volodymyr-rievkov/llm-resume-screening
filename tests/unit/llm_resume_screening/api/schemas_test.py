from typing import Any

import pytest
from pydantic import BaseModel

from llm_resume_screening.api.schemas import (
    RequirementIn,
    RequirementOut,
    RequirementPatch,
    RequirementsOut,
    ResumeIn,
    ResumeOut,
    VacancyIn,
)
from llm_resume_screening.domain.models import Category, ResumeStatus
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from tests.shared.factories.domain import RequirementFactory, ResumeFactory
from tests.shared.factories.settings import SettingsFactory

RAW = "a\ud800b"
CLEAN = "a\ufffdb"


@pytest.mark.parametrize(
    ("model", "field", "others"),
    [
        (VacancyIn, "text", {}),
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


def test_requirement_patch_text_stays_optional() -> None:
    assert RequirementPatch().text is None
    assert RequirementPatch(text=None).text is None


@pytest.mark.parametrize(("extra", "too_long"), [(0, False), (1, True)])
def test_requirement_out_from_domain_drops_session_and_flags_over_long_text(extra: int, too_long: bool) -> None:
    settings = SettingsFactory.build()
    limit = allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)
    requirement = RequirementFactory.build(text="x" * (limit + extra))

    out = RequirementOut.from_domain(requirement, settings)

    assert out.model_dump() == {**requirement.model_dump(exclude={"session_id"}), "text_too_long": too_long}


@pytest.mark.parametrize(("count", "approved"), [(0, False), (2, True)])
def test_requirements_out_from_domain(count: int, approved: bool) -> None:
    settings = SettingsFactory.build()
    requirements = [RequirementFactory.build() for _ in range(count)]

    out = RequirementsOut.from_domain(requirements, approved=approved, settings=settings)

    assert out.items == [RequirementOut.from_domain(r, settings) for r in requirements]
    assert (out.approved, out.limits) == (approved, dict(CATEGORY_LIMITS))


@pytest.mark.parametrize(("status", "error"), [(ResumeStatus.DONE, None), (ResumeStatus.FAILED, "boom")])
def test_resume_out_from_domain_counts_text_chars(status: ResumeStatus, error: str | None) -> None:
    resume = ResumeFactory.build(status=status, error=error)

    out = ResumeOut.from_domain(resume)

    assert out.model_dump() == {
        "id": resume.id,
        "filename": resume.filename,
        "char_count": len(resume.text),
        "status": status,
        "error": error,
    }
