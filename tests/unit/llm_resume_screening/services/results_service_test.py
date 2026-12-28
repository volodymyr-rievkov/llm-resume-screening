from typing import Any

import pytest

from llm_resume_screening.domain.models import Category, Rating, Requirement, Resume, ResumeStatus, Session
from llm_resume_screening.domain.scoring import CategoryCount
from llm_resume_screening.services import results_service as service
from llm_resume_screening.services.results_service import Results
from llm_resume_screening.storage.repository import ResultsInputs
from tests.shared.factories.domain import RatingFactory, RequirementFactory, ResumeFactory, SessionFactory

CRITICAL, MUST_HAVE, NICE = Category.CRITICAL, Category.MUST_HAVE, Category.NICE_TO_HAVE


def _req(id_: int, category: Category, position: int, **kwargs: Any) -> Requirement:
    return RequirementFactory.build(id=id_, category=category, position=position, included=True, **kwargs)


def _resume(id_: int, position: int, status: ResumeStatus = ResumeStatus.DONE, **kwargs: Any) -> Resume:
    return ResumeFactory.build(id=id_, position=position, status=status, **kwargs)


def _setup(repo: Any, resumes: list[Resume], requirements: list[Requirement], ratings: list[Rating]) -> Session:
    repo.read_results_inputs.return_value = ResultsInputs(resumes=resumes, requirements=requirements, ratings=ratings)
    return SessionFactory.build()


async def _results(repo: Any, resumes: list[Resume], requirements: list[Requirement], ratings: list[Rating]) -> Results:
    session = _setup(repo, resumes, requirements, ratings)
    return await service.build_results(repo, session)


async def test_loads_data_of_the_session(repo):
    session = _setup(repo, [], [], [])

    results = await service.build_results(repo, session)

    assert results == Results(evaluated=[], not_evaluated=[])
    repo.read_results_inputs.assert_awaited_once_with(session.id)
    repo.list_resumes.assert_not_called()
    repo.list_requirements.assert_not_called()
    repo.list_ratings.assert_not_called()


async def test_no_done_resumes_gives_empty_evaluated(repo):
    pending = _resume(1, 1, ResumeStatus.PENDING, error=None)

    results = await _results(repo, [pending], [_req(1, CRITICAL, 1)], [])

    assert results.evaluated == []
    assert [c.resume_id for c in results.not_evaluated] == [1]


async def test_ranked_by_group_then_score_then_position_with_one_based_rank(repo):
    reqs = [_req(1, CRITICAL, 1), _req(2, MUST_HAVE, 2)]
    resumes = [_resume(n, n) for n in (1, 2, 3, 4, 5)]
    # resume: (critical rating, must_have rating)
    table = {1: (1, 0), 2: (1, 2), 3: (2, 1), 4: (2, 1), 5: (0, 2)}
    ratings = [
        RatingFactory.build(resume_id=rid, requirement_id=req_id, rating=value)
        for rid, pair in table.items()
        for req_id, value in zip((1, 2), pair, strict=True)
    ]

    results = await _results(repo, resumes, reqs, ratings)

    # all-met group first (3 then 4 on a score tie, by position), then partly met (2 before 1 by score), then not found
    assert [(c.rank, c.resume_id) for c in results.evaluated] == [(1, 3), (2, 4), (3, 2), (4, 1), (5, 5)]
    assert [c.group.value for c in results.evaluated] == [
        "all_critical_met",
        "all_critical_met",
        "critical_partly_met",
        "critical_partly_met",
        "critical_not_found",
    ]


async def test_ties_in_score_are_ordered_by_position_not_by_input_order(repo):
    reqs = [_req(1, CRITICAL, 1)]
    resumes = [_resume(7, 2), _resume(8, 1)]
    ratings = [RatingFactory.build(resume_id=r, requirement_id=1, rating=2) for r in (7, 8)]

    results = await _results(repo, resumes, reqs, ratings)

    assert [c.resume_id for c in results.evaluated] == [8, 7]


async def test_score_rounded_to_two_decimals_after_sorting(repo, mocker):
    reqs = [_req(1, CRITICAL, 1)]
    resumes = [_resume(1, 1), _resume(2, 2)]
    ratings = [RatingFactory.build(resume_id=r, requirement_id=1, rating=2) for r in (1, 2)]
    mocker.patch.object(service, "compute_score", side_effect=[70.004, 70.006])

    results = await _results(repo, resumes, reqs, ratings)

    assert [(c.resume_id, c.score) for c in results.evaluated] == [(2, 70.01), (1, 70.0)]


async def test_counts_and_unconfirmed_count(repo):
    reqs = [_req(1, CRITICAL, 1), _req(2, MUST_HAVE, 2), _req(3, MUST_HAVE, 3)]
    ratings = [
        RatingFactory.build(resume_id=1, requirement_id=1, rating=2),
        RatingFactory.build(resume_id=1, requirement_id=2, rating=1, evidence_confirmed=False),
        RatingFactory.build(resume_id=1, requirement_id=3, rating=2, evidence_confirmed=False),
    ]

    results = await _results(repo, [_resume(1, 1)], reqs, ratings)

    candidate = results.evaluated[0]
    assert candidate.counts == {
        CRITICAL: CategoryCount(met=1, total=1),
        MUST_HAVE: CategoryCount(met=1, total=2),
        NICE: CategoryCount(met=0, total=0),
    }
    assert candidate.unconfirmed_count == 2


async def test_ratings_ordered_like_llm_ids_and_carry_requirement_data(repo):
    nice = _req(1, NICE, 1, text="nice text")
    must_2 = _req(2, MUST_HAVE, 2)
    critical = _req(3, CRITICAL, 3, text="critical text")
    must_1 = _req(4, MUST_HAVE, 1)
    ratings = [
        RatingFactory.build(resume_id=1, requirement_id=r.id, rating=1) for r in (nice, must_2, critical, must_1)
    ]

    results = await _results(repo, [_resume(1, 1)], [nice, must_2, critical, must_1], ratings)

    views = results.evaluated[0].ratings
    assert [v.requirement_id for v in views] == [3, 4, 2, 1]
    assert (views[0].category, views[0].requirement_text) == (CRITICAL, "critical text")
    assert (views[3].category, views[3].requirement_text) == (NICE, "nice text")
    source = ratings[2]
    assert (views[0].rating, views[0].explanation, views[0].quote, views[0].evidence_confirmed) == (
        source.rating,
        source.explanation,
        source.quote,
        source.evidence_confirmed,
    )


async def test_excluded_requirements_and_other_resumes_ratings_are_ignored(repo):
    included = _req(1, CRITICAL, 1)
    excluded = RequirementFactory.build(id=2, category=MUST_HAVE, position=2, included=False)
    ratings = [
        RatingFactory.build(resume_id=1, requirement_id=1, rating=2),
        RatingFactory.build(resume_id=1, requirement_id=2, rating=0, evidence_confirmed=False),
        RatingFactory.build(resume_id=2, requirement_id=1, rating=0),
    ]

    results = await _results(repo, [_resume(1, 1)], [included, excluded], ratings)

    candidate = results.evaluated[0]
    assert [v.requirement_id for v in candidate.ratings] == [1]
    assert candidate.counts[MUST_HAVE] == CategoryCount(met=0, total=0)
    assert candidate.unconfirmed_count == 0
    assert candidate.score == 100.0


async def test_not_evaluated_listed_by_position_with_status_and_error(repo):
    reqs = [_req(1, CRITICAL, 1)]
    resumes = [
        _resume(1, 4, ResumeStatus.FAILED, error="boom"),
        _resume(2, 1, ResumeStatus.PENDING, error=None),
        _resume(3, 3, ResumeStatus.PROCESSING, error=None),
        _resume(4, 2),
    ]
    ratings = [RatingFactory.build(resume_id=4, requirement_id=1, rating=2)]

    results = await _results(repo, resumes, reqs, ratings)

    assert [(p.resume_id, p.status, p.error) for p in results.not_evaluated] == [
        (2, ResumeStatus.PENDING, None),
        (3, ResumeStatus.PROCESSING, None),
        (1, ResumeStatus.FAILED, "boom"),
    ]
    assert [p.filename for p in results.not_evaluated] == [
        resumes[1].filename,
        resumes[2].filename,
        resumes[0].filename,
    ]
    assert [c.resume_id for c in results.evaluated] == [4]


async def test_each_candidate_shows_the_model_stored_on_its_resume(repo):
    reqs = [_req(1, CRITICAL, 1)]
    resumes = [_resume(1, 1, model="model-a"), _resume(2, 2, model="model-b")]
    ratings = [RatingFactory.build(resume_id=r, requirement_id=1, rating=2) for r in (1, 2)]

    results = await _results(repo, resumes, reqs, ratings)

    assert {c.resume_id: c.model for c in results.evaluated} == {1: "model-a", 2: "model-b"}


@pytest.mark.parametrize("shortened", [True, False])
@pytest.mark.parametrize("status", [ResumeStatus.DONE, ResumeStatus.PENDING, ResumeStatus.FAILED])
async def test_shortened_flag_is_reported_for_every_resume(repo, shortened, status):
    resume = _resume(1, 1, status, shortened=shortened)

    results = await _results(
        repo, [resume], [_req(1, CRITICAL, 1)], [RatingFactory.build(resume_id=1, requirement_id=1)]
    )

    flags = [c.shortened for c in results.evaluated] + [c.shortened for c in results.not_evaluated]
    assert flags == [shortened]
