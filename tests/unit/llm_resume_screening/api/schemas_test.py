from typing import Any

import pytest
from pydantic import BaseModel

from llm_resume_screening.api.schemas import RequirementIn, RequirementPatch, ResumeIn, VacancyIn
from llm_resume_screening.domain.models import Category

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
