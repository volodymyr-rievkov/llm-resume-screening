import pytest

from llm_resume_screening.domain.models import Category, Group
from llm_resume_screening.domain.scoring import (
    CategoryCount,
    category_share,
    compute_score,
    count_by_category,
    determine_group,
    ranking_key,
)

CRITICAL, MUST, NICE = Category.CRITICAL, Category.MUST_HAVE, Category.NICE_TO_HAVE


@pytest.mark.parametrize(
    ("ratings", "expected"),
    [([], None), ([2, 2], 1.0), ([0], 0.0), ([1], 0.5), ([2, 1, 0], 0.5)],
)
def test_category_share(ratings, expected):
    assert category_share(ratings) == expected


@pytest.mark.parametrize(
    ("ratings", "expected"),
    [
        ({CRITICAL: [2, 2, 1], MUST: [2, 1, 0, 2], NICE: [0, 0]}, 63.541666666666),
        ({CRITICAL: [2, 2], MUST: [1, 1, 0, 0], NICE: []}, 69.117647058823),
        ({CRITICAL: [2, 0], MUST: [2, 2, 2, 2], NICE: []}, 70.588235294117),
        ({CRITICAL: [], MUST: [], NICE: [2]}, 100.0),
    ],
)
def test_compute_score_worked_examples(ratings, expected):
    assert compute_score(ratings) == pytest.approx(expected)


def test_compute_score_all_empty_raises():
    with pytest.raises(ValueError, match="empty"):
        compute_score({CRITICAL: [], MUST: [], NICE: []})


def test_compute_score_missing_keys_count_as_empty():
    assert compute_score({MUST: [2]}) == pytest.approx(100.0)


@pytest.mark.parametrize("category", list(Category))
def test_single_non_empty_category_gets_full_weight(category):
    assert compute_score({category: [1]}) == pytest.approx(50.0)
    assert compute_score({category: [2, 2]}) == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("critical", "group"),
    [
        ([], Group.ALL_CRITICAL_MET),
        ([2, 2], Group.ALL_CRITICAL_MET),
        ([2, 1], Group.CRITICAL_PARTLY_MET),
        ([1, 1], Group.CRITICAL_PARTLY_MET),
        ([2, 0], Group.CRITICAL_NOT_FOUND),
        ([1, 0], Group.CRITICAL_NOT_FOUND),
    ],
)
def test_determine_group(critical, group):
    assert determine_group(critical) == group


def test_count_by_category_has_every_key_and_empty_is_zero():
    counts = count_by_category({CRITICAL: [2, 1, 0]})

    assert counts == {
        CRITICAL: CategoryCount(met=1, total=3),
        MUST: CategoryCount(met=0, total=0),
        NICE: CategoryCount(met=0, total=0),
    }


def test_count_by_category_empty_input():
    counts = count_by_category({})

    assert set(counts) == set(Category)
    assert all(c == CategoryCount(met=0, total=0) for c in counts.values())


def test_ranking_key_sorts_group_then_score_then_position():
    a, b, c = (
        Group.ALL_CRITICAL_MET,
        Group.CRITICAL_PARTLY_MET,
        Group.CRITICAL_NOT_FOUND,
    )
    candidates = [("A70", a, 70, 3), ("C90", c, 90, 4), ("B80", b, 80, 5)]
    candidates += [("A90 pos2", a, 90, 2), ("A90 pos1", a, 90, 1)]

    ranked = sorted(candidates, key=lambda x: ranking_key(x[1], x[2], x[3]))

    assert [x[0] for x in ranked] == ["A90 pos1", "A90 pos2", "A70", "B80", "C90"]
