"""Category limits and weights; see specs/resume-screening-prototype/SPEC.md section 4.2."""

from collections.abc import Mapping
from typing import Final

from llm_resume_screening.domain.models import Category

CATEGORY_LIMITS: Final[Mapping[Category, int]] = {
    Category.CRITICAL: 5,
    Category.MUST_HAVE: 10,
    Category.NICE_TO_HAVE: 5,
}
CATEGORY_WEIGHTS: Final[Mapping[Category, float]] = {
    Category.CRITICAL: 0.50,
    Category.MUST_HAVE: 0.35,
    Category.NICE_TO_HAVE: 0.15,
}
MAX_VACANCY_NAME_CHARS: Final = 100


def allowed_chars(limit: int, tolerance_percent: int) -> int:
    return limit * (100 + tolerance_percent) // 100
