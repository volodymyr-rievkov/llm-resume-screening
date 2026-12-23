import csv
import io

import pytest

from llm_resume_screening.domain.models import Category, Group, ResumeStatus
from llm_resume_screening.domain.scoring import CategoryCount
from llm_resume_screening.services.csv_export import results_to_csv
from llm_resume_screening.services.results_service import (
    CandidateResult,
    PendingCandidate,
    RatingView,
    Results,
)

HEADER = [
    "rank",
    "resume",
    "status",
    "group",
    "score",
    "category",
    "requirement",
    "rating",
    "explanation",
    "quote",
    "evidence_confirmed",
    "model",
    "error",
]


def _view(**kwargs) -> RatingView:
    defaults = {
        "requirement_id": 1,
        "category": Category.CRITICAL,
        "requirement_text": "Python",
        "rating": 2,
        "explanation": "knows it",
        "quote": "Python dev",
        "evidence_confirmed": True,
    }
    return RatingView(**(defaults | kwargs))


def _candidate(rank: int, ratings: list[RatingView], **kwargs) -> CandidateResult:
    defaults = {
        "resume_id": rank,
        "filename": f"cv{rank}.pdf",
        "rank": rank,
        "group": Group.ALL_CRITICAL_MET,
        "score": 87.5,
        "counts": {c: CategoryCount(met=0, total=0) for c in Category},
        "unconfirmed_count": 0,
        "ratings": ratings,
    }
    return CandidateResult(**(defaults | kwargs))


def _parse(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline="")))


def test_header_is_exact_and_lines_end_with_crlf():
    text = results_to_csv(Results(model="m", evaluated=[], not_evaluated=[]))

    assert text == ",".join(HEADER) + "\r\n"


def test_one_row_per_rating_in_rank_then_rating_order():
    first = _candidate(1, [_view(requirement_id=1), _view(requirement_id=2, requirement_text="SQL", rating=1)])
    second = _candidate(2, [_view(requirement_id=3, requirement_text="Go")], group=Group.CRITICAL_PARTLY_MET, score=40)

    rows = _parse(results_to_csv(Results(model="m", evaluated=[first, second], not_evaluated=[])))

    assert rows[0] == HEADER
    assert [(r[0], r[1], r[6]) for r in rows[1:]] == [
        ("1", "cv1.pdf", "Python"),
        ("1", "cv1.pdf", "SQL"),
        ("2", "cv2.pdf", "Go"),
    ]
    assert rows[1] == [
        "1", "cv1.pdf", "done", "all_critical_met", "87.5", "critical", "Python", "2", "knows it", "Python dev",
        "yes", "m", "",
    ]  # fmt: skip
    assert rows[3][3:5] == ["critical_partly_met", "40.0"]


@pytest.mark.parametrize(("confirmed", "expected"), [(True, "yes"), (False, "no")])
def test_evidence_confirmed_is_yes_or_no(confirmed, expected):
    candidate = _candidate(1, [_view(evidence_confirmed=confirmed)])

    rows = _parse(results_to_csv(Results(model="m", evaluated=[candidate], not_evaluated=[])))

    assert rows[1][10] == expected


def test_missing_quote_is_an_empty_cell():
    candidate = _candidate(1, [_view(rating=0, quote=None)])

    rows = _parse(results_to_csv(Results(model="m", evaluated=[candidate], not_evaluated=[])))

    assert rows[1][9] == ""


def test_not_evaluated_rows_have_empty_columns_and_the_error():
    pending = [
        PendingCandidate(resume_id=1, filename="a.pdf", status=ResumeStatus.PENDING, error=None),
        PendingCandidate(resume_id=2, filename="b.pdf", status=ResumeStatus.FAILED, error="boom"),
    ]

    rows = _parse(results_to_csv(Results(model="m", evaluated=[], not_evaluated=pending)))

    assert rows[1:] == [
        ["", "a.pdf", "pending", "", "", "", "", "", "", "", "", "", ""],
        ["", "b.pdf", "failed", "", "", "", "", "", "", "", "", "", "boom"],
    ]


def test_commas_quotes_newlines_and_cyrillic_round_trip():
    tricky = 'він сказав: "так", ок\nдругий рядок'  # noqa: RUF001
    candidate = _candidate(
        1, [_view(explanation=tricky, quote="a, b", requirement_text='Мова, "англійська"')], filename="резюме, 1.pdf"
    )

    rows = _parse(results_to_csv(Results(model="m", evaluated=[candidate], not_evaluated=[])))

    assert (rows[1][1], rows[1][6], rows[1][8], rows[1][9]) == ("резюме, 1.pdf", 'Мова, "англійська"', tricky, "a, b")
