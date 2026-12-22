import math

import pytest

from llm_resume_screening.domain.models import Category
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, CATEGORY_WEIGHTS


@pytest.mark.parametrize(
    ("category", "limit", "weight"),
    [
        (Category.CRITICAL, 5, 0.50),
        (Category.MUST_HAVE, 10, 0.35),
        (Category.NICE_TO_HAVE, 5, 0.15),
    ],
)
def test_limits_and_weights(category, limit, weight):
    assert CATEGORY_LIMITS[category] == limit
    assert CATEGORY_WEIGHTS[category] == weight


def test_weights_sum_to_one():
    assert math.isclose(sum(CATEGORY_WEIGHTS.values()), 1.0)


@pytest.mark.parametrize("table", [CATEGORY_LIMITS, CATEGORY_WEIGHTS])
def test_tables_cover_every_category(table):
    assert set(table) == set(Category)
