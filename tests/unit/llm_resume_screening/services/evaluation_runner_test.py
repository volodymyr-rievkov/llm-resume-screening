import asyncio
from collections.abc import Callable, Sequence
from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import RatingDraft, Resume, ResumeStatus
from llm_resume_screening.services import evaluation_runner
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.services.resume_evaluator import EvaluationOutcome
from tests.shared.factories.domain import (
    EvaluationOutcomeFactory,
    RatingDraftFactory,
    RequirementFactory,
    ResumeFactory,
    SessionFactory,
)
from tests.shared.fake_llm import FakeLlmClient

SESSION_ID = "session-1"
CONCURRENCY = "evaluation_llm_max_concurrency"
RATE_LIMIT_MESSAGE = "Rate limit reached. Try again in 12 s."
WAIT_TIMEOUT = 1  # seconds; a broken runner fails a test instead of hanging it


def _queue(repo: Any, resumes: Sequence[Resume]) -> None:
    """`claim_next_pending` yields the resumes in order, then None."""
    pending = list(resumes)

    async def claim(_session_id: str) -> Resume | None:
        return pending.pop(0) if pending else None

    repo.claim_next_pending.side_effect = claim


@pytest.fixture
def included() -> list[Any]:
    return RequirementFactory.batch(2, included=True)


@pytest.fixture
def drafts() -> list[RatingDraft]:
    return RatingDraftFactory.batch(2)


@pytest.fixture
def limited_outcome() -> EvaluationOutcome:
    return EvaluationOutcomeFactory.build(ratings=[], error=RATE_LIMIT_MESSAGE, rate_limited=True)


@pytest.fixture
def evaluate(mocker: MockerFixture, drafts: list[RatingDraft]) -> Any:
    outcome = EvaluationOutcomeFactory.build(ratings=drafts)
    return mocker.patch.object(evaluation_runner, "evaluate_resume", return_value=outcome)


@pytest.fixture
def build_runner(
    repo: Any, client: FakeLlmClient, sleep: Any, included: list[Any], settings: Settings
) -> Callable[[int], EvaluationRunner]:
    repo.get_session.return_value = SessionFactory.build(id=SESSION_ID, requirements_approved=True)
    repo.list_requirements.return_value = [*included, RequirementFactory.build(included=False)]
    repo.list_rated_requirement_ids.return_value = set()

    def build(concurrency: int = 1) -> EvaluationRunner:
        return EvaluationRunner(repo, client, settings.model_copy(update={CONCURRENCY: concurrency}), sleep)

    return build


@pytest.fixture
def runner(build_runner: Callable[[int], EvaluationRunner]) -> EvaluationRunner:
    return build_runner(1)


async def test_start_twice_runs_one_task(runner: EvaluationRunner, repo: Any, evaluate: Any) -> None:
    _queue(repo, [])

    runner.start(SESSION_ID)
    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.claim_next_pending.assert_awaited_once_with(SESSION_ID)


async def test_worker_stops_when_nothing_is_pending(runner: EvaluationRunner, repo: Any, evaluate: Any) -> None:
    _queue(repo, [])

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    evaluate.assert_not_called()
    repo.set_resume_status.assert_not_called()


@pytest.fixture
def expected_call(
    client: FakeLlmClient, included: list[Any], settings: Settings, sleep: Any
) -> Callable[[str], tuple[Any, ...]]:
    """Positional arguments `evaluate_resume` is expected to get for a resume text."""
    return lambda text: (client, included, text, settings.model_copy(update={CONCURRENCY: 1}), sleep)


async def test_success_saves_ratings_and_marks_done(
    runner: EvaluationRunner, repo: Any, evaluate: Any, client: FakeLlmClient, drafts: list[RatingDraft]
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.save_ratings.assert_awaited_once_with(resume.id, drafts)
    repo.set_resume_status.assert_awaited_once_with(resume.id, ResumeStatus.DONE, model=client.model)


async def test_evaluates_with_the_included_requirements(
    runner: EvaluationRunner, repo: Any, evaluate: Any, expected_call: Callable[[str], tuple[Any, ...]]
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.list_requirements.assert_awaited_once_with(SESSION_ID)
    evaluate.assert_awaited_once_with(*expected_call(resume.text))


async def test_only_requirements_without_a_stored_rating_are_sent(
    runner: EvaluationRunner, repo: Any, evaluate: Any, included: list[Any]
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])
    repo.list_rated_requirement_ids.return_value = {included[0].id}

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.list_rated_requirement_ids.assert_awaited_once_with(resume.id)
    assert evaluate.await_args.args[1] == included[1:]


async def test_nothing_missing_evaluates_an_empty_list_and_marks_done(
    runner: EvaluationRunner, repo: Any, evaluate: Any, included: list[Any]
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])
    repo.list_rated_requirement_ids.return_value = {requirement.id for requirement in included}
    evaluate.return_value = EvaluationOutcomeFactory.build(ratings=[])

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert evaluate.await_args.args[1] == []
    repo.save_ratings.assert_not_called()
    repo.set_resume_status.assert_awaited_once_with(resume.id, ResumeStatus.DONE, model=None)


async def test_a_failing_rated_lookup_marks_only_that_resume_failed(
    runner: EvaluationRunner, repo: Any, evaluate: Any, client: FakeLlmClient
) -> None:
    first, second = ResumeFactory.build(), ResumeFactory.build()
    _queue(repo, [first, second])
    repo.list_rated_requirement_ids.side_effect = [RuntimeError("disk"), set()]

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_any_await(
        first.id, ResumeStatus.FAILED, error=evaluation_runner.UNEXPECTED_ERROR_MESSAGE
    )
    repo.set_resume_status.assert_any_await(second.id, ResumeStatus.DONE, model=client.model)
    evaluate.assert_awaited_once()


async def test_failed_evaluation_marks_failed_and_batch_continues(
    runner: EvaluationRunner,
    repo: Any,
    evaluate: Any,
    client: FakeLlmClient,
    drafts: list[RatingDraft],
) -> None:
    first, second = ResumeFactory.build(), ResumeFactory.build()
    _queue(repo, [first, second])
    evaluate.side_effect = [EvaluationOutcomeFactory.build(ratings=[], error="boom"), evaluate.return_value]

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_any_await(first.id, ResumeStatus.FAILED, error="boom", model=None)
    repo.set_resume_status.assert_any_await(second.id, ResumeStatus.DONE, model=client.model)
    repo.save_ratings.assert_awaited_once_with(second.id, drafts)


async def test_failed_evaluation_with_usable_ratings_saves_them_with_the_model(
    runner: EvaluationRunner, repo: Any, evaluate: Any, client: FakeLlmClient, drafts: list[RatingDraft]
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])
    evaluate.return_value = EvaluationOutcomeFactory.build(ratings=drafts, error="boom")

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.save_ratings.assert_awaited_once_with(resume.id, drafts)
    repo.set_resume_status.assert_awaited_once_with(resume.id, ResumeStatus.FAILED, error="boom", model=client.model)


async def test_rate_limit_stops_batch_and_leaves_the_rest_pending(
    runner: EvaluationRunner, repo: Any, evaluate: Any, limited_outcome: EvaluationOutcome
) -> None:
    resumes = ResumeFactory.batch(3)
    _queue(repo, resumes)
    evaluate.return_value = limited_outcome

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_awaited_once_with(
        resumes[0].id, ResumeStatus.FAILED, error=RATE_LIMIT_MESSAGE, model=None
    )
    repo.claim_next_pending.assert_awaited_once()
    repo.save_ratings.assert_not_called()
    assert not runner.is_running(SESSION_ID)


async def test_rate_limit_with_every_rating_usable_marks_done_and_stops_the_batch(
    runner: EvaluationRunner, repo: Any, evaluate: Any, client: FakeLlmClient, drafts: list[RatingDraft]
) -> None:
    resumes = ResumeFactory.batch(2)
    _queue(repo, resumes)
    evaluate.return_value = EvaluationOutcomeFactory.build(ratings=drafts, rate_limited=True)

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.save_ratings.assert_awaited_once_with(resumes[0].id, drafts)
    repo.set_resume_status.assert_awaited_once_with(resumes[0].id, ResumeStatus.DONE, model=client.model)
    repo.claim_next_pending.assert_awaited_once()


async def test_rate_limit_lets_the_other_worker_finish_its_resume(
    build_runner: Callable[[int], EvaluationRunner],
    repo: Any,
    evaluate: Any,
    client: FakeLlmClient,
    limited_outcome: EvaluationOutcome,
) -> None:
    runner = build_runner(2)
    limited, finishing, untouched = ResumeFactory.batch(3)
    _queue(repo, [limited, finishing, untouched])
    finishing_started, release = asyncio.Event(), asyncio.Event()

    success: EvaluationOutcome = evaluate.return_value

    async def run(_client: Any, _requirements: Any, text: str, *_rest: Any) -> EvaluationOutcome:
        if text == limited.text:
            await asyncio.wait_for(finishing_started.wait(), timeout=WAIT_TIMEOUT)
            return limited_outcome
        finishing_started.set()
        await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
        return success

    evaluate.side_effect = run

    runner.start(SESSION_ID)
    await asyncio.wait_for(finishing_started.wait(), timeout=WAIT_TIMEOUT)
    await asyncio.sleep(0)  # let the limited worker record the failure before the other finishes
    release.set()
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_any_await(limited.id, ResumeStatus.FAILED, error=RATE_LIMIT_MESSAGE, model=None)
    repo.set_resume_status.assert_any_await(finishing.id, ResumeStatus.DONE, model=client.model)
    assert repo.claim_next_pending.await_count == 2
    assert untouched.id not in {call.args[0] for call in repo.set_resume_status.await_args_list}


async def test_rate_limit_stops_claiming_before_the_failed_status_is_recorded(
    build_runner: Callable[[int], EvaluationRunner],
    repo: Any,
    evaluate: Any,
    limited_outcome: EvaluationOutcome,
) -> None:
    runner = build_runner(2)
    limited, finishing, untouched = ResumeFactory.batch(3)
    _queue(repo, [limited, finishing, untouched])
    finishing_started, failure_recording, write_gate = asyncio.Event(), asyncio.Event(), asyncio.Event()

    success: EvaluationOutcome = evaluate.return_value

    async def run(_client: Any, _requirements: Any, text: str, *_rest: Any) -> EvaluationOutcome:
        if text == limited.text:
            await asyncio.wait_for(finishing_started.wait(), timeout=WAIT_TIMEOUT)
            return limited_outcome
        finishing_started.set()
        await asyncio.wait_for(
            failure_recording.wait(), timeout=WAIT_TIMEOUT
        )  # finishes only while the FAILED write of the other worker is blocked
        return success

    async def record(_resume_id: int, status: ResumeStatus, **_kwargs: Any) -> None:
        if status == ResumeStatus.FAILED:
            failure_recording.set()
            await asyncio.wait_for(write_gate.wait(), timeout=WAIT_TIMEOUT)

    evaluate.side_effect = run
    repo.set_resume_status.side_effect = record

    runner.start(SESSION_ID)
    await asyncio.wait_for(failure_recording.wait(), timeout=WAIT_TIMEOUT)
    await asyncio.sleep(0)  # the finishing worker records DONE and decides whether to claim again
    await asyncio.sleep(0)
    write_gate.set()
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert repo.claim_next_pending.await_count == 2


@pytest.mark.parametrize("concurrency", [1, 2, 3])
async def test_concurrency_equals_the_setting(
    build_runner: Callable[[int], EvaluationRunner],
    repo: Any,
    evaluate: Any,
    concurrency: int,
) -> None:
    runner = build_runner(concurrency)
    _queue(repo, ResumeFactory.batch(4))
    active = peak = 0
    saturated, release = asyncio.Event(), asyncio.Event()

    success: EvaluationOutcome = evaluate.return_value

    async def run(*_args: Any) -> EvaluationOutcome:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if active == concurrency:
            saturated.set()
        await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
        active -= 1
        return success

    evaluate.side_effect = run

    runner.start(SESSION_ID)
    await asyncio.wait_for(saturated.wait(), timeout=WAIT_TIMEOUT)
    release.set()
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert peak == concurrency
    assert repo.save_ratings.await_count == 4


async def test_cancel_resets_the_processing_resume_to_pending(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])
    started = asyncio.Event()

    async def run(*_args: Any) -> EvaluationOutcome:
        started.set()
        await asyncio.Event().wait()
        return EvaluationOutcomeFactory.build()

    evaluate.side_effect = run

    runner.start(SESSION_ID)
    await asyncio.wait_for(started.wait(), timeout=WAIT_TIMEOUT)
    await runner.cancel(SESSION_ID)

    repo.set_resume_status.assert_awaited_once_with(resume.id, ResumeStatus.PENDING)
    repo.reset_processing.assert_awaited_once_with(SESSION_ID)
    assert not runner.is_running(SESSION_ID)


async def test_cancel_during_the_failed_write_resets_processing_after_the_task_ended(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [ResumeFactory.build()])
    evaluate.return_value = EvaluationOutcomeFactory.build(ratings=[], error="boom")
    writing = asyncio.Event()
    running_at_reset: list[bool] = []

    async def write(_resume_id: int, _status: ResumeStatus, **_kwargs: Any) -> None:
        writing.set()
        await asyncio.wait_for(asyncio.Event().wait(), timeout=WAIT_TIMEOUT)

    async def reset(_session_id: str) -> int:
        running_at_reset.append(runner.is_running(SESSION_ID))
        return 1

    repo.set_resume_status.side_effect = write
    repo.reset_processing.side_effect = reset

    runner.start(SESSION_ID)
    await asyncio.wait_for(writing.wait(), timeout=WAIT_TIMEOUT)
    await asyncio.wait_for(runner.cancel(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.reset_processing.assert_awaited_once_with(SESSION_ID)
    assert running_at_reset == [False]


async def test_cancel_before_the_task_runs_is_clean(runner: EvaluationRunner, repo: Any, evaluate: Any) -> None:
    runner.start(SESSION_ID)
    await runner.cancel(SESSION_ID)

    assert not runner.is_running(SESSION_ID)
    repo.claim_next_pending.assert_not_called()


async def test_cancel_without_a_task_is_a_no_op(runner: EvaluationRunner, repo: Any) -> None:
    await runner.cancel(SESSION_ID)

    assert not runner.is_running(SESSION_ID)
    repo.reset_processing.assert_not_called()


async def test_is_running_while_running_and_false_after_and_restartable(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [ResumeFactory.build()])

    assert not runner.is_running(SESSION_ID)
    runner.start(SESSION_ID)
    assert runner.is_running(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)
    assert not runner.is_running(SESSION_ID)

    _queue(repo, [ResumeFactory.build()])
    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)
    assert repo.save_ratings.await_count == 2


async def test_sessions_run_independently(runner: EvaluationRunner, repo: Any, evaluate: Any) -> None:
    _queue(repo, [])

    runner.start("a")
    assert runner.is_running("a")
    assert not runner.is_running("b")
    await asyncio.wait_for(runner.wait("a"), timeout=WAIT_TIMEOUT)


async def test_wait_without_a_task_returns(runner: EvaluationRunner) -> None:
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)


async def test_unexpected_error_marks_failed_with_fixed_message_and_batch_continues(
    runner: EvaluationRunner, repo: Any, evaluate: Any, client: FakeLlmClient
) -> None:
    first, second = ResumeFactory.build(), ResumeFactory.build()
    _queue(repo, [first, second])
    evaluate.side_effect = [RuntimeError("secret detail"), evaluate.return_value]

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_any_await(
        first.id, ResumeStatus.FAILED, error=evaluation_runner.UNEXPECTED_ERROR_MESSAGE
    )
    repo.set_resume_status.assert_any_await(second.id, ResumeStatus.DONE, model=client.model)
    assert evaluation_runner.UNEXPECTED_ERROR_MESSAGE == "Unexpected error during evaluation."
    assert not runner.is_running(SESSION_ID)


async def test_unexpected_error_does_not_stop_the_batch_like_a_rate_limit(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    resumes = ResumeFactory.batch(3)
    _queue(repo, resumes)
    evaluate.side_effect = RuntimeError("boom")

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert repo.claim_next_pending.await_count == len(resumes) + 1


async def test_cancel_all_cancels_every_session_and_resets_their_processing_resumes(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    resume_a, resume_b = ResumeFactory.build(), ResumeFactory.build()
    claims = {"a": [resume_a], "b": [resume_b]}
    started = {"a": asyncio.Event(), "b": asyncio.Event()}

    async def claim(session_id: str) -> Resume | None:
        return claims[session_id].pop(0) if claims[session_id] else None

    async def run(_client: Any, _requirements: Any, text: str, *_rest: Any) -> EvaluationOutcome:
        started["a" if text == resume_a.text else "b"].set()
        await asyncio.Event().wait()
        return EvaluationOutcomeFactory.build()

    repo.claim_next_pending.side_effect = claim
    evaluate.side_effect = run

    runner.start("a")
    runner.start("b")
    for event in started.values():
        await asyncio.wait_for(event.wait(), timeout=WAIT_TIMEOUT)
    await asyncio.wait_for(runner.cancel_all(), timeout=WAIT_TIMEOUT)

    repo.set_resume_status.assert_any_await(resume_a.id, ResumeStatus.PENDING)
    repo.set_resume_status.assert_any_await(resume_b.id, ResumeStatus.PENDING)
    assert not runner.is_running("a")
    assert not runner.is_running("b")


async def test_cancel_all_without_tasks_is_a_no_op(runner: EvaluationRunner) -> None:
    await asyncio.wait_for(runner.cancel_all(), timeout=WAIT_TIMEOUT)


async def _settle(runner: EvaluationRunner) -> None:
    """Wait until no task runs for the session, including tasks started by a restart request."""
    while runner.is_running(SESSION_ID):
        await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)


@pytest.mark.parametrize(
    "session",
    [None, SessionFactory.build(id=SESSION_ID, requirements_approved=False)],
    ids=["deleted", "not_approved"],
)
async def test_task_for_a_missing_or_unapproved_session_claims_nothing(
    runner: EvaluationRunner, repo: Any, evaluate: Any, session: Any
) -> None:
    repo.get_session.return_value = session
    _queue(repo, ResumeFactory.batch(1))

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    repo.get_session.assert_awaited_once_with(SESSION_ID)
    repo.claim_next_pending.assert_not_called()
    evaluate.assert_not_called()


async def test_start_while_the_task_is_ending_runs_a_new_task_for_the_late_resume(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    late = ResumeFactory.build()
    claims: list[Resume | None] = [None, late, None]  # the first worker already got None when start is called
    first_claim_started, release = asyncio.Event(), asyncio.Event()

    async def claim(_session_id: str) -> Resume | None:
        result = claims.pop(0)
        if result is None and not first_claim_started.is_set():
            first_claim_started.set()
            await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
        return result

    repo.claim_next_pending.side_effect = claim

    runner.start(SESSION_ID)
    await asyncio.wait_for(first_claim_started.wait(), timeout=WAIT_TIMEOUT)
    runner.start(SESSION_ID)
    release.set()
    await _settle(runner)

    repo.save_ratings.assert_awaited_once()
    assert repo.save_ratings.await_args.args[0] == late.id
    assert repo.get_session.await_count == 2


@pytest.mark.parametrize("requests_before_limit", [True, False], ids=["before_the_limit", "during_the_stop"])
async def test_a_rate_limit_stop_drops_the_restart_request(
    runner: EvaluationRunner,
    repo: Any,
    evaluate: Any,
    limited_outcome: EvaluationOutcome,
    requests_before_limit: bool,
) -> None:
    limited, waiting = ResumeFactory.batch(2)
    _queue(repo, [limited, waiting])
    evaluating, release, recording = asyncio.Event(), asyncio.Event(), asyncio.Event()
    write_gate = asyncio.Event()

    async def run(*_args: Any) -> EvaluationOutcome:
        evaluating.set()
        await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
        return limited_outcome

    async def record(_resume_id: int, status: ResumeStatus, **_kwargs: Any) -> None:
        recording.set()
        await asyncio.wait_for(write_gate.wait(), timeout=WAIT_TIMEOUT)

    evaluate.side_effect = run
    repo.set_resume_status.side_effect = record

    runner.start(SESSION_ID)
    await asyncio.wait_for(evaluating.wait(), timeout=WAIT_TIMEOUT)
    if requests_before_limit:
        runner.start(SESSION_ID)
    release.set()
    await asyncio.wait_for(recording.wait(), timeout=WAIT_TIMEOUT)
    if not requests_before_limit:
        runner.start(SESSION_ID)
    write_gate.set()
    await _settle(runner)

    repo.set_resume_status.assert_awaited_once_with(
        limited.id, ResumeStatus.FAILED, error=RATE_LIMIT_MESSAGE, model=None
    )
    assert repo.get_session.await_count == 1
    assert repo.claim_next_pending.await_count == 1


async def test_a_task_that_raised_still_restarts_when_requested(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    resume = ResumeFactory.build()
    _queue(repo, [resume])
    evaluating, release = asyncio.Event(), asyncio.Event()

    async def run(*_args: Any) -> EvaluationOutcome:
        evaluating.set()
        await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
        raise RuntimeError("boom")

    evaluate.side_effect = run
    repo.set_resume_status.side_effect = [RuntimeError("write failed"), None]

    runner.start(SESSION_ID)
    await asyncio.wait_for(evaluating.wait(), timeout=WAIT_TIMEOUT)
    runner.start(SESSION_ID)
    release.set()
    with pytest.raises(ExceptionGroup):
        await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)
    await _settle(runner)

    assert repo.get_session.await_count == 2


async def test_a_failed_status_write_resets_the_session_processing_resumes(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [ResumeFactory.build()])
    evaluate.side_effect = RuntimeError("boom")
    repo.set_resume_status.side_effect = OSError("disk")

    runner.start(SESSION_ID)
    with pytest.raises(ExceptionGroup) as raised:
        await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert raised.value.exceptions[0].args == ("disk",)
    repo.reset_processing.assert_awaited_once_with(SESSION_ID)
    assert not runner.is_running(SESSION_ID)


async def test_a_failing_reset_does_not_hide_the_original_error(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [ResumeFactory.build()])
    evaluate.side_effect = RuntimeError("boom")
    repo.set_resume_status.side_effect = OSError("disk")
    repo.reset_processing.side_effect = RuntimeError("reset failed")

    runner.start(SESSION_ID)
    with pytest.raises(ExceptionGroup) as raised:
        await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)

    assert raised.value.exceptions[0].args == ("disk",)
    repo.reset_processing.assert_awaited_once_with(SESSION_ID)


async def test_start_while_idle_after_a_finished_task_starts_one_task_only(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [])

    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.wait(SESSION_ID), timeout=WAIT_TIMEOUT)
    await _settle(runner)

    assert repo.get_session.await_count == 1


@pytest.mark.parametrize("cancel_all", [False, True], ids=["cancel", "cancel_all"])
async def test_cancel_clears_a_restart_request(
    runner: EvaluationRunner, repo: Any, evaluate: Any, cancel_all: bool
) -> None:
    _queue(repo, [ResumeFactory.build()])
    started = asyncio.Event()

    async def run(*_args: Any) -> EvaluationOutcome:
        started.set()
        await asyncio.Event().wait()
        return EvaluationOutcomeFactory.build()

    evaluate.side_effect = run

    runner.start(SESSION_ID)
    await asyncio.wait_for(started.wait(), timeout=WAIT_TIMEOUT)
    runner.start(SESSION_ID)
    await asyncio.wait_for(runner.cancel_all() if cancel_all else runner.cancel(SESSION_ID), timeout=WAIT_TIMEOUT)
    await asyncio.sleep(0)  # a wrongly restarted task would begin here

    assert not runner.is_running(SESSION_ID)
    assert repo.get_session.await_count == 1


async def test_start_while_a_cancel_is_finishing_does_not_restart(
    runner: EvaluationRunner, repo: Any, evaluate: Any
) -> None:
    _queue(repo, [ResumeFactory.build()])
    started, resetting, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def run(*_args: Any) -> EvaluationOutcome:
        started.set()
        await asyncio.Event().wait()
        return EvaluationOutcomeFactory.build()

    async def record(*_args: Any, **_kwargs: Any) -> None:
        resetting.set()
        await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)

    evaluate.side_effect = run
    repo.set_resume_status.side_effect = record

    runner.start(SESSION_ID)
    await asyncio.wait_for(started.wait(), timeout=WAIT_TIMEOUT)
    cancelling = asyncio.create_task(runner.cancel(SESSION_ID))
    await asyncio.wait_for(resetting.wait(), timeout=WAIT_TIMEOUT)
    runner.start(SESSION_ID)  # the cancelled task is still registered, so this is only a restart request
    release.set()
    await asyncio.wait_for(cancelling, timeout=WAIT_TIMEOUT)
    await asyncio.sleep(0)
    assert not runner.is_running(SESSION_ID)
    assert repo.get_session.await_count == 1

    repo.set_resume_status.side_effect = None
    _queue(repo, [])
    runner.start(SESSION_ID)  # a leftover request would make this task start once more
    await _settle(runner)

    assert repo.get_session.await_count == 2
