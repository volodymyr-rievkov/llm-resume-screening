"""Scoring calculations; see docs/specs/resume-screening-prototype/SPEC.md section 4.3."""

from collections.abc import Mapping, Sequence

from llm_resume_screening.domain.models import Category, FrozenModel, Group
from llm_resume_screening.domain.rules import CATEGORY_WEIGHTS

_MAX_RATING = 2
_GROUP_ORDER = {
    Group.ALL_CRITICAL_MET: 0,
    Group.CRITICAL_PARTLY_MET: 1,
    Group.CRITICAL_NOT_FOUND: 2,
}


class CategoryCount(FrozenModel):
    met: int
    total: int


def category_share(ratings: Sequence[int]) -> float | None:
    if not ratings:
        return None
    return sum(ratings) / (_MAX_RATING * len(ratings))


def compute_score(ratings: Mapping[Category, Sequence[int]]) -> float:
    shares = {c: s for c in Category if (s := category_share(ratings.get(c, ()))) is not None}
    if not shares:
        msg = "cannot compute a score: every category is empty"
        raise ValueError(msg)
    total_weight = sum(CATEGORY_WEIGHTS[c] for c in shares)
    return 100 * sum(CATEGORY_WEIGHTS[c] / total_weight * share for c, share in shares.items())


def determine_group(critical_ratings: Sequence[int]) -> Group:
    if any(r == 0 for r in critical_ratings):
        return Group.CRITICAL_NOT_FOUND
    if all(r == _MAX_RATING for r in critical_ratings):
        return Group.ALL_CRITICAL_MET
    return Group.CRITICAL_PARTLY_MET


def count_by_category(ratings: Mapping[Category, Sequence[int]]) -> dict[Category, CategoryCount]:
    return {
        c: CategoryCount(
            met=sum(1 for r in ratings.get(c, ()) if r == _MAX_RATING),
            total=len(ratings.get(c, ())),
        )
        for c in Category
    }


def ranking_key(group: Group, score: float, position: int) -> tuple[int, float, int]:
    return (_GROUP_ORDER[group], -score, position)
