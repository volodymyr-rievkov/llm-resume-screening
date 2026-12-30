"""Category limits and weights, and length limits; see docs/specs/resume-screening-prototype/SPEC.md section 4.2."""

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
MAX_REQUIREMENT_CHARS: Final = 100
MAX_QUOTE_CHARS: Final = 150
MAX_EXPLANATION_CHARS: Final = 200
LENGTH_TOLERANCE_PERCENT: Final = 5


def allowed_chars(limit: int) -> int:
    """The longest accepted text for a limit stated to the LLM."""
    return limit * (100 + LENGTH_TOLERANCE_PERCENT) // 100
