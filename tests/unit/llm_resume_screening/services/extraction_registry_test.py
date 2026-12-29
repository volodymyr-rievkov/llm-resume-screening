import asyncio
import contextlib
import inspect

import pytest

from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.extraction_registry import ExtractionRegistry

WAIT_SECONDS = 1  # a broken registry fails a test instead of hanging it


class _Work:
    """Work that waits for `release`; records whether it started, ended or was cancelled."""

    def __init__(self, result: str = "done", error: Exception | None = None) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.ended = False
        self.cancelled = False
        self._result = result
        self._error = error

    async def __call__(self) -> str:
        self.started.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        finally:
            self.ended = True
        if self._error:
            raise self._error
        return self._result


async def _start(registry: ExtractionRegistry, session_id: str, work: _Work) -> asyncio.Task[str]:
    caller = asyncio.create_task(registry.run(session_id, work()))
    await asyncio.wait_for(work.started.wait(), WAIT_SECONDS)
    return caller


async def test_running_only_until_the_task_ends() -> None:
    registry, work = ExtractionRegistry(), _Work("result")
    assert not registry.is_running("s1")

    caller = await _start(registry, "s1", work)
    assert registry.is_running("s1")
    work.release.set()

    assert await asyncio.wait_for(caller, WAIT_SECONDS) == "result"
    assert not registry.is_running("s1")


async def test_released_on_an_error_so_a_later_run_works() -> None:
    registry, work = ExtractionRegistry(), _Work(error=RuntimeError("boom"))
    caller = await _start(registry, "s1", work)
    work.release.set()

    with pytest.raises(RuntimeError, match="boom"):
        await asyncio.wait_for(caller, WAIT_SECONDS)

    assert not registry.is_running("s1")
    later = _Work("again")
    later.release.set()
    assert await asyncio.wait_for(registry.run("s1", later()), WAIT_SECONDS) == "again"


async def test_second_run_is_refused_and_its_work_is_closed_without_starting() -> None:
    registry, first, second = ExtractionRegistry(), _Work(), _Work()
    caller = await _start(registry, "s1", first)
    refused = second()

    with pytest.raises(AppError) as raised:
        await registry.run("s1", refused)

    assert raised.value.code is ErrorCode.EXTRACTION_RUNNING
    assert inspect.getcoroutinestate(refused) == inspect.CORO_CLOSED  # so no "never awaited" warning
    assert not second.started.is_set()
    assert registry.is_running("s1")
    first.release.set()
    assert await asyncio.wait_for(caller, WAIT_SECONDS) == "done"


async def test_two_sessions_are_independent() -> None:
    registry, first, second = ExtractionRegistry(), _Work("one"), _Work("two")
    first_caller = await _start(registry, "s1", first)
    second_caller = await _start(registry, "s2", second)

    first.release.set()
    assert await asyncio.wait_for(first_caller, WAIT_SECONDS) == "one"

    assert (registry.is_running("s1"), registry.is_running("s2")) == (False, True)
    second.release.set()
    assert await asyncio.wait_for(second_caller, WAIT_SECONDS) == "two"


async def test_cancel_waits_for_the_end_and_the_caller_gets_session_not_found() -> None:
    registry, work, other = ExtractionRegistry(), _Work(), _Work()
    caller = await _start(registry, "s1", work)
    other_caller = await _start(registry, "s2", other)

    await asyncio.wait_for(registry.cancel("s1"), WAIT_SECONDS)

    assert (work.cancelled, work.ended) == (True, True)
    assert not registry.is_running("s1")
    with pytest.raises(AppError) as raised:
        await asyncio.wait_for(caller, WAIT_SECONDS)
    assert raised.value.code is ErrorCode.SESSION_NOT_FOUND
    assert registry.is_running("s2")
    other.release.set()
    assert await asyncio.wait_for(other_caller, WAIT_SECONDS) == "done"


async def test_cancel_with_nothing_running_does_nothing() -> None:
    registry = ExtractionRegistry()

    await asyncio.wait_for(registry.cancel("s1"), WAIT_SECONDS)

    assert not registry.is_running("s1")


async def test_cancelled_caller_propagates_cancelled_error_and_stops_the_work() -> None:
    registry, work = ExtractionRegistry(), _Work()
    caller = await _start(registry, "s1", work)

    caller.cancel()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(caller, WAIT_SECONDS)
    assert (work.cancelled, work.ended) == (True, True)
    assert not registry.is_running("s1")


async def test_cancelled_caller_propagates_even_when_cancel_was_also_called() -> None:
    registry, work = ExtractionRegistry(), _Work()
    caller = await _start(registry, "s1", work)

    canceller = asyncio.create_task(registry.cancel("s1"))
    await asyncio.sleep(0)  # `cancel` has asked the task to stop
    caller.cancel()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(caller, WAIT_SECONDS)
    await asyncio.wait_for(canceller, WAIT_SECONDS)


async def _run(registry: ExtractionRegistry, session_id: str, work: _Work) -> None:
    """Run the work to its end, whatever that is."""
    work.release.set()
    with contextlib.suppress(RuntimeError):
        await asyncio.wait_for(registry.run(session_id, work()), WAIT_SECONDS)


def _failing() -> _Work:
    return _Work(error=RuntimeError("boom"))


async def test_failed_from_an_error_until_the_next_run_starts() -> None:
    registry, later = ExtractionRegistry(), _Work()
    assert not registry.has_failed("s1")

    await _run(registry, "s1", _failing())
    assert (registry.has_failed("s1"), registry.has_failed("s2")) == (True, False)

    caller = await _start(registry, "s1", later)
    assert not registry.has_failed("s1")
    later.release.set()
    await asyncio.wait_for(caller, WAIT_SECONDS)
    assert not registry.has_failed("s1")


async def test_failed_after_a_cancelled_caller() -> None:
    registry = ExtractionRegistry()
    caller = await _start(registry, "s1", _Work())

    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(caller, WAIT_SECONDS)

    assert registry.has_failed("s1")


async def test_refused_run_does_not_count_as_a_failure() -> None:
    registry, work = ExtractionRegistry(), _Work()
    caller = await _start(registry, "s1", work)

    with pytest.raises(AppError):
        await registry.run("s1", _Work()())

    assert not registry.has_failed("s1")
    work.release.set()
    await asyncio.wait_for(caller, WAIT_SECONDS)


@pytest.mark.parametrize("running", [True, False])
async def test_cancel_leaves_no_failure(running) -> None:
    registry = ExtractionRegistry()
    await _run(registry, "s1", _failing())
    caller = await _start(registry, "s1", _Work()) if running else None

    await asyncio.wait_for(registry.cancel("s1"), WAIT_SECONDS)

    assert not registry.has_failed("s1")
    if caller:
        with pytest.raises(AppError):
            await asyncio.wait_for(caller, WAIT_SECONDS)
