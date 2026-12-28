"""Evaluation runner with the real repository (SQLite) and a scripted LLM client; SPEC section 8.5."""

import asyncio

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, Resume, ResumeStatus
from llm_resume_screening.domain.rules import CATEGORY_LIMITS
from llm_resume_screening.llm.client import LlmError, LlmProviderError, LlmRateLimitError, LlmRequest
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.storage.repository import Repository
from tests.shared.factories.domain import NewRequirementFactory, NewResumeFactory, RatingDraftFactory
from tests.shared.fake_llm import FakeLlmClient
from tests.shared.llm_responses import ratings_json, schema_ids

RESUME = "Senior Python developer who leads a team of five engineers."
PYTHON_QUOTE = "Senior Python developer"
TEAM_QUOTE = "leads a team"
GOOD = ratings_json(("R1", 2, "Uses Python", PYTHON_QUOTE), ("R2", 1, "Leads a team", TEAM_QUOTE))
INVALID = "not json"
RATE_LIMIT_MESSAGE = "Rate limit reached. Try again in 12 s."
WAIT_SECONDS = 5


class _GrowingClient(FakeLlmClient):
    """Adds a resume to the session during its first call, i.e. while the runner is working."""

    def __init__(self, responses: list[str | LlmError], repository: Repository, session_id: str) -> None:
        super().__init__(responses)
        self._repository = repository
        self._session_id = session_id
        self.added = False

    async def complete_json(self, request: LlmRequest) -> str:
        if not self.added:
            self.added = True
            await self._repository.add_resume(self._session_id, NewResumeFactory.build(text=RESUME))
        return await super().complete_json(request)


class _SecondCallStalls(FakeLlmClient):
    """The second call sets `stalled` and never returns; the others are scripted."""

    def __init__(self, responses: list[str | LlmError]) -> None:
        super().__init__(responses)
        self.stalled = asyncio.Event()
        self._calls = 0

    async def complete_json(self, request: LlmRequest) -> str:
        self._calls += 1
        if self._calls == 2:
            self.stalled.set()
            await asyncio.Event().wait()
        return await super().complete_json(request)


async def _session_with_resumes(repository: Repository, count: int) -> str:
    session = await repository.create_session()
    for _ in range(2):
        await repository.add_requirement(session.id, NewRequirementFactory.build(category=Category.CRITICAL))
    for _ in range(count):
        await repository.add_resume(session.id, NewResumeFactory.build(text=RESUME))
    return session.id


async def test_only_the_requirements_within_the_category_limit_are_requested(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session = await repository.create_session()
    limit = CATEGORY_LIMITS[Category.CRITICAL]
    requirements = [
        await repository.add_requirement(session.id, NewRequirementFactory.build(category=Category.CRITICAL))
        for _ in range(limit + 1)
    ]
    await repository.add_resume(session.id, NewResumeFactory.build(text=RESUME))
    ids = [f"R{number}" for number in range(1, limit + 1)]
    client = FakeLlmClient([ratings_json(*((i, 0, "No evidence", None) for i in ids))])
    runner = _runner(repository, client, settings, sleep)

    runner.start(session.id)
    await asyncio.wait_for(runner.wait(session.id), timeout=WAIT_SECONDS)

    (request,) = client.requests
    assert schema_ids(request.schema, "ratings") == ids
    assert {r.requirement_id for r in await repository.list_ratings(session.id)} == {r.id for r in requirements[:limit]}
    assert [r.status for r in await _resumes(repository, session.id)] == [ResumeStatus.DONE]


def _runner(
    repository: Repository, client: FakeLlmClient, settings: Settings, sleep: Sleep, concurrency: int = 1
) -> EvaluationRunner:
    settings = settings.model_copy(update={"evaluation_llm_max_concurrency": concurrency})
    return EvaluationRunner(repository, client, settings, sleep)


async def _resumes(repository: Repository, session_id: str) -> list[Resume]:
    return await repository.list_resumes(session_id)


async def test_all_resumes_reach_done_with_stored_ratings(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 3)
    client = FakeLlmClient([GOOD] * 3)

    runner = _runner(repository, client, settings, sleep, concurrency=2)
    runner.start(session_id)
    await runner.wait(session_id)

    resumes = await _resumes(repository, session_id)
    assert [r.status for r in resumes] == [ResumeStatus.DONE] * 3
    assert {r.model for r in resumes} == {client.model}
    ratings = await repository.list_ratings(session_id)
    assert len(ratings) == 6
    assert {rating.explanation for rating in ratings} == {"Uses Python", "Leads a team"}


async def test_resume_added_while_running_is_evaluated(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 1)
    client = _GrowingClient([GOOD, GOOD], repository, session_id)

    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await runner.wait(session_id)

    resumes = await _resumes(repository, session_id)
    assert [r.status for r in resumes] == [ResumeStatus.DONE, ResumeStatus.DONE]


async def test_failing_resume_does_not_stop_the_others(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 3)
    attempts = 1 + settings.evaluation_llm_validation_retries
    client = FakeLlmClient([GOOD, *[INVALID] * attempts, GOOD])

    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await runner.wait(session_id)

    statuses = [r.status for r in await _resumes(repository, session_id)]
    assert statuses == [ResumeStatus.DONE, ResumeStatus.FAILED, ResumeStatus.DONE]


async def test_rate_limit_stops_the_batch_and_a_later_start_finishes_the_rest(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 3)
    attempts = 1 + settings.evaluation_llm_max_retries
    client = FakeLlmClient([GOOD, *[LlmRateLimitError(12.0)] * attempts, GOOD, GOOD])

    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await runner.wait(session_id)

    first, limited, rest = await _resumes(repository, session_id)
    assert (first.status, limited.status, rest.status) == (
        ResumeStatus.DONE,
        ResumeStatus.FAILED,
        ResumeStatus.PENDING,
    )
    assert limited.error == RATE_LIMIT_MESSAGE
    assert not runner.is_running(session_id)

    runner.start(session_id)
    await runner.wait(session_id)

    assert [r.status for r in await _resumes(repository, session_id)] == [
        ResumeStatus.DONE,
        ResumeStatus.FAILED,
        ResumeStatus.DONE,
    ]


async def test_rate_limit_on_the_retry_stores_the_usable_ratings_and_fails_the_resume(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 2)
    partial = ratings_json(("R1", 2, "Uses Python", PYTHON_QUOTE))
    client = FakeLlmClient([partial, *[LlmRateLimitError(12.0)] * (1 + settings.evaluation_llm_max_retries)])

    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)

    first, second = await _resumes(repository, session_id)
    assert (first.status, first.error, first.model) == (ResumeStatus.FAILED, RATE_LIMIT_MESSAGE, client.model)
    assert second.status == ResumeStatus.PENDING
    assert [(r.resume_id, r.explanation) for r in await repository.list_ratings(session_id)] == [
        (first.id, "Uses Python")
    ]


async def test_failed_resume_queued_again_while_the_last_worker_is_exiting_is_evaluated(
    repository: Repository, settings: Settings, sleep: Sleep, mocker: MockerFixture
) -> None:
    session_id = await _session_with_resumes(repository, 1)
    client = FakeLlmClient([LlmProviderError("down"), GOOD])
    runner = _runner(repository, client, settings, sleep)
    claim, exiting, release = repository.claim_next_pending, asyncio.Event(), asyncio.Event()

    async def gated_claim(sid: str) -> Resume | None:
        claimed = await claim(sid)
        if claimed is None:  # the worker already decided to exit
            exiting.set()
            await asyncio.wait_for(release.wait(), timeout=WAIT_SECONDS)
        return claimed

    mocker.patch.object(repository, "claim_next_pending", side_effect=gated_claim)
    runner.start(session_id)
    await asyncio.wait_for(exiting.wait(), timeout=WAIT_SECONDS)  # resume failed, worker about to end

    await repository.requeue_failed(session_id)  # an evaluation start arrives now
    runner.start(session_id)
    release.set()
    while runner.is_running(session_id):
        await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)

    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.DONE]
    assert len(client.requests) == 2


async def test_a_failed_status_write_leaves_the_resume_pending_and_a_new_start_evaluates_it(
    repository: Repository, settings: Settings, sleep: Sleep, mocker: MockerFixture
) -> None:
    session_id = await _session_with_resumes(repository, 1)
    client = FakeLlmClient([INVALID] * (1 + settings.evaluation_llm_validation_retries) + [GOOD])
    real_set_status = repository.set_resume_status
    failures = iter([OSError("disk")])

    async def flaky(resume_id: int, status: ResumeStatus, **kwargs: object) -> None:
        if status is ResumeStatus.FAILED and (error := next(failures, None)) is not None:
            raise error
        await real_set_status(resume_id, status, **kwargs)  # type: ignore[arg-type]

    mocker.patch.object(repository, "set_resume_status", side_effect=flaky)
    runner = _runner(repository, client, settings, sleep)

    runner.start(session_id)
    with pytest.raises(ExceptionGroup):
        await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)

    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.PENDING]
    runner.start(session_id)
    await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)
    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.DONE]


async def test_a_double_start_before_a_rate_limit_does_not_restart_the_batch(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 2)
    attempts = 1 + settings.evaluation_llm_max_retries
    client = FakeLlmClient([*[LlmRateLimitError(12.0)] * attempts, GOOD])
    runner = _runner(repository, client, settings, sleep)

    runner.start(session_id)
    runner.start(session_id)
    await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)

    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.FAILED, ResumeStatus.PENDING]
    assert not runner.is_running(session_id)


async def test_a_new_start_requests_only_the_missing_rating_of_a_failed_resume(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session = await repository.create_session()
    rated, missing = [
        await repository.add_requirement(session.id, NewRequirementFactory.build(category=Category.CRITICAL, text=text))
        for text in ("Python experience", "Team leadership")
    ]
    resume = await repository.add_resume(
        session.id, NewResumeFactory.build(text=RESUME, status=ResumeStatus.FAILED, error="boom")
    )
    await repository.save_ratings(resume.id, [RatingDraftFactory.build(requirement_id=rated.id)], "earlier-model")
    client = FakeLlmClient([ratings_json(("R1", 1, "Leads a team", TEAM_QUOTE))])
    runner = _runner(repository, client, settings, sleep)

    await repository.requeue_failed(session.id)
    runner.start(session.id)
    await asyncio.wait_for(runner.wait(session.id), timeout=WAIT_SECONDS)

    (request,) = client.requests
    assert schema_ids(request.schema, "ratings") == ["R1"]
    assert missing.text in request.user
    assert rated.text not in request.user
    assert {r.requirement_id for r in await repository.list_ratings(session.id)} == {rated.id, missing.id}
    assert [r.status for r in await _resumes(repository, session.id)] == [ResumeStatus.DONE]


async def test_a_cancel_during_the_failed_write_leaves_nothing_processing(
    repository: Repository, settings: Settings, sleep: Sleep, mocker: MockerFixture
) -> None:
    session_id = await _session_with_resumes(repository, 1)
    client = FakeLlmClient([LlmProviderError("down"), GOOD])
    write, writing = repository.set_resume_status, asyncio.Event()

    async def gated_write(resume_id: int, status: ResumeStatus, **kwargs: object) -> None:
        if status is ResumeStatus.FAILED:
            writing.set()
            await asyncio.wait_for(asyncio.Event().wait(), timeout=WAIT_SECONDS)
        await write(resume_id, status, **kwargs)  # type: ignore[arg-type]

    mocker.patch.object(repository, "set_resume_status", side_effect=gated_write)
    runner = _runner(repository, client, settings, sleep)

    runner.start(session_id)
    await asyncio.wait_for(writing.wait(), timeout=WAIT_SECONDS)
    await asyncio.wait_for(runner.cancel(session_id), timeout=WAIT_SECONDS)

    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.PENDING]
    runner.start(session_id)
    await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)
    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.DONE]


async def test_a_cancel_during_the_done_write_keeps_the_model_with_the_ratings(
    repository: Repository, settings: Settings, sleep: Sleep, mocker: MockerFixture
) -> None:
    session_id = await _session_with_resumes(repository, 1)
    client = FakeLlmClient([GOOD])
    write, writing = repository.set_resume_status, asyncio.Event()

    async def gated_write(resume_id: int, status: ResumeStatus, **kwargs: object) -> None:
        if status is ResumeStatus.DONE:
            writing.set()
            await asyncio.wait_for(asyncio.Event().wait(), timeout=WAIT_SECONDS)
        await write(resume_id, status, **kwargs)  # type: ignore[arg-type]

    mocker.patch.object(repository, "set_resume_status", side_effect=gated_write)
    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await asyncio.wait_for(writing.wait(), timeout=WAIT_SECONDS)
    await asyncio.wait_for(runner.cancel(session_id), timeout=WAIT_SECONDS)

    requirement, *_ = await repository.list_requirements(session_id)
    _, second = await repository.list_requirements(session_id)
    order = [(Category.MUST_HAVE, requirement.id), (second.category, second.id)]
    await repository.reorder_requirements(session_id, order)

    (resume,) = await _resumes(repository, session_id)
    assert (resume.status, resume.model) == (ResumeStatus.DONE, client.model)
    assert len(await repository.list_ratings(session_id)) == 2
    assert len(client.requests) == 1


async def test_restart_during_a_running_evaluation_rates_every_requirement_of_every_resume_again(
    repository: Repository, settings: Settings, sleep: Sleep
) -> None:
    session_id = await _session_with_resumes(repository, 2)
    again = ratings_json(("R1", 0, "Rated again", None), ("R2", 0, "Rated again", None))
    client = _SecondCallStalls([GOOD, again, again])
    runner = _runner(repository, client, settings, sleep)
    runner.start(session_id)
    await asyncio.wait_for(client.stalled.wait(), timeout=WAIT_SECONDS)
    assert len(await repository.list_ratings(session_id)) == 2

    await runner.cancel(session_id)
    await repository.clear_ratings(session_id)
    assert await repository.list_ratings(session_id) == []
    await repository.requeue_failed(session_id)
    runner.start(session_id)
    await asyncio.wait_for(runner.wait(session_id), timeout=WAIT_SECONDS)

    assert [r.status for r in await _resumes(repository, session_id)] == [ResumeStatus.DONE] * 2
    ratings = await repository.list_ratings(session_id)
    requirements = await repository.list_requirements(session_id)
    resumes = await _resumes(repository, session_id)
    assert {(r.resume_id, r.requirement_id) for r in ratings} == {(c.id, q.id) for c in resumes for q in requirements}
    assert {r.explanation for r in ratings} == {"Rated again"}
