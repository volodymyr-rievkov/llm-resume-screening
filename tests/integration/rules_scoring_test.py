import pytest

from llm_resume_screening.domain.models import Category, Group
from llm_resume_screening.domain.rules import CATEGORY_WEIGHTS
from llm_resume_screening.domain.scoring import (
    CategoryCount,
    compute_score,
    count_by_category,
    determine_group,
    ranking_key,
)

C, M, N = Category.CRITICAL, Category.MUST_HAVE, Category.NICE_TO_HAVE


def test_three_candidates_rank_by_group_then_score() -> None:
    # Listed in position order; the last one has the best score but a missed critical.
    candidates = [
        {C: [1, 1], M: [1, 0], N: [0]},
        {C: [2, 2], M: [2, 1], N: [2]},
        {C: [0, 2], M: [2, 2], N: [2]},
    ]
    scores = [compute_score(r) for r in candidates]
    groups = [determine_group(r[C]) for r in candidates]
    assert scores == [pytest.approx(33.75), pytest.approx(91.25), pytest.approx(75)]
    assert groups == [Group.CRITICAL_PARTLY_MET, Group.ALL_CRITICAL_MET, Group.CRITICAL_NOT_FOUND]
    order = sorted(range(3), key=lambda i: ranking_key(groups[i], scores[i], i))
    assert order == [1, 0, 2]
    assert count_by_category(candidates[1]) == {
        C: CategoryCount(met=2, total=2),
        M: CategoryCount(met=1, total=2),
        N: CategoryCount(met=1, total=1),
    }


def test_empty_nice_to_have_redistributes_weights() -> None:
    ratings = {C: [2, 1], M: [2, 2], N: []}
    expected = (
        100 * (CATEGORY_WEIGHTS[C] * 0.75 + CATEGORY_WEIGHTS[M] * 1.0) / (CATEGORY_WEIGHTS[C] + CATEGORY_WEIGHTS[M])
    )
    assert compute_score(ratings) == pytest.approx(expected)
    assert count_by_category(ratings)[N] == CategoryCount(met=0, total=0)


@pytest.mark.parametrize("ratings", [{}, {C: [], M: [], N: []}])
def test_all_categories_empty_raises(ratings: dict[Category, list[int]]) -> None:
    with pytest.raises(ValueError, match="every category is empty"):
        compute_score(ratings)
