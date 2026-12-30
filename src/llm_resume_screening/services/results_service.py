"""Ranked results; see docs/specs/resume-screening-prototype/SPEC.md section 8.6."""

from collections import defaultdict

from llm_resume_screening.domain.models import (
    Category,
    FrozenModel,
    Group,
    Rating,
    Requirement,
    Resume,
    ResumeStatus,
    Session,
)
from llm_resume_screening.domain.scoring import (
    CategoryCount,
    compute_score,
    count_by_category,
    determine_group,
    ranking_key,
)
from llm_resume_screening.services.resume_evaluator import send_order
from llm_resume_screening.storage.repository import Repository


class RatingView(FrozenModel):
    requirement_id: int
    category: Category
    requirement_text: str
    rating: int
    explanation: str
    quote: str | None
    evidence_confirmed: bool


class CandidateResult(FrozenModel):
    resume_id: int
    filename: str
    shortened: bool
    model: str
    rank: int
    group: Group
    score: float
    counts: dict[Category, CategoryCount]
    unconfirmed_count: int
    ratings: list[RatingView]


class PendingCandidate(FrozenModel):
    resume_id: int
    filename: str
    shortened: bool
    status: ResumeStatus
    error: str | None


class Results(FrozenModel):
    evaluated: list[CandidateResult]
    not_evaluated: list[PendingCandidate]


def _candidate(
    resume: Resume, ordered: list[Requirement], ratings: dict[int, Rating]
) -> tuple[Group, float, CandidateResult]:
    pairs = [(r, ratings[r.id]) for r in ordered if r.id in ratings]
    by_category: dict[Category, list[int]] = defaultdict(list)
    for requirement, rating in pairs:
        by_category[requirement.category].append(rating.rating)
    group = determine_group(by_category[Category.CRITICAL])
    views = [
        RatingView(
            requirement_id=requirement.id,
            category=requirement.category,
            requirement_text=requirement.text,
            rating=rating.rating,
            explanation=rating.explanation,
            quote=rating.quote,
            evidence_confirmed=rating.evidence_confirmed,
        )
        for requirement, rating in pairs
    ]
    score = compute_score(by_category)
    result = CandidateResult(
        resume_id=resume.id,
        filename=resume.filename,
        shortened=resume.shortened,
        model=resume.model or "",
        rank=0,
        group=group,
        score=score,
        counts=count_by_category(by_category),
        unconfirmed_count=sum(1 for _, rating in pairs if not rating.evidence_confirmed),
        ratings=views,
    )
    return group, score, result


async def build_results(repo: Repository, session: Session) -> Results:
    inputs = await repo.read_results_inputs(session.id)
    resumes = sorted(inputs.resumes, key=lambda r: r.position)
    included = [r for r in inputs.requirements if r.included]
    ordered = [requirement for _, requirement in send_order(included)]
    scored = []
    for resume in resumes:
        if resume.status is not ResumeStatus.DONE:
            continue
        ratings = {x.requirement_id: x for x in inputs.ratings if x.resume_id == resume.id}
        group, score, result = _candidate(resume, ordered, ratings)
        scored.append((ranking_key(group, score, resume.position), result))
    evaluated = [
        result.model_copy(update={"rank": rank, "score": round(result.score, 2)})
        for rank, (_, result) in enumerate(sorted(scored, key=lambda item: item[0]), start=1)
    ]
    pending = [
        PendingCandidate(resume_id=r.id, filename=r.filename, shortened=r.shortened, status=r.status, error=r.error)
        for r in resumes
        if r.status is not ResumeStatus.DONE
    ]
    return Results(evaluated=evaluated, not_evaluated=pending)
