"""CSV export of results; see docs/specs/resume-screening-prototype/SPEC.md section 8.7."""

import csv
import io

from llm_resume_screening.domain.models import ResumeStatus
from llm_resume_screening.services.results_service import Results

HEADER = [
    "rank",
    "resume",
    "shortened",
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


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe(text: str) -> str:
    """Neutralize spreadsheet formulas (SPEC 8.7)."""
    return f"'{text}" if text.startswith(FORMULA_PREFIXES) else text


def _yes_no(*, flag: bool) -> str:
    return "yes" if flag else "no"


def results_to_csv(results: Results) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEADER)
    for candidate in results.evaluated:
        for view in candidate.ratings:
            writer.writerow(
                [
                    candidate.rank,
                    _safe(candidate.filename),
                    _yes_no(flag=candidate.shortened),
                    ResumeStatus.DONE.value,
                    candidate.group.value,
                    candidate.score,
                    view.category.value,
                    _safe(view.requirement_text),
                    view.rating,
                    _safe(view.explanation),
                    _safe(view.quote or ""),
                    _yes_no(flag=view.evidence_confirmed),
                    _safe(candidate.model),
                    "",
                ]
            )
    for pending in results.not_evaluated:
        row = [""] * len(HEADER)
        row[1], row[2] = _safe(pending.filename), _yes_no(flag=pending.shortened)
        row[3], row[13] = pending.status.value, _safe(pending.error or "")
        writer.writerow(row)
    return out.getvalue()
