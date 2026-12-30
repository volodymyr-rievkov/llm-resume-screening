import math

import pytest

from llm_resume_screening.domain import rules
from llm_resume_screening.domain.models import Category
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, CATEGORY_WEIGHTS, allowed_chars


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


@pytest.mark.parametrize(
    ("limit", "tolerance_percent", "expected"),
    [(100, 5, 105), (150, 5, 157), (200, 5, 210), (150, 0, 150), (10, 50, 15), (19, 5, 19)],
)
def test_allowed_chars(mocker, limit, tolerance_percent, expected):
    mocker.patch.object(rules, "LENGTH_TOLERANCE_PERCENT", tolerance_percent)

    assert allowed_chars(limit) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("MAX_VACANCY_NAME_CHARS", 100),
        ("MAX_REQUIREMENT_CHARS", 100),
        ("MAX_QUOTE_CHARS", 150),
        ("MAX_EXPLANATION_CHARS", 200),
        ("LENGTH_TOLERANCE_PERCENT", 5),
    ],
)
def test_length_limits_match_spec(name, expected):
    assert getattr(rules, name) == expected
