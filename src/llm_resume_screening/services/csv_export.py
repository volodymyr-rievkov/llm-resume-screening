"""CSV export of results; see specs/resume-screening-prototype/SPEC.md section 8.7."""

import csv
import io

from llm_resume_screening.domain.models import ResumeStatus
from llm_resume_screening.services.results_service import Results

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


def results_to_csv(results: Results) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEADER)
    for candidate in results.evaluated:
        for view in candidate.ratings:
            writer.writerow(
                [
                    candidate.rank,
                    candidate.filename,
                    ResumeStatus.DONE.value,
                    candidate.group.value,
                    candidate.score,
                    view.category.value,
                    view.requirement_text,
                    view.rating,
                    view.explanation,
                    view.quote or "",
                    "yes" if view.evidence_confirmed else "no",
                    results.model,
                    "",
                ]
            )
    for pending in results.not_evaluated:
        row = [""] * len(HEADER)
        row[1], row[2], row[12] = pending.filename, pending.status.value, pending.error or ""
        writer.writerow(row)
    return out.getvalue()
