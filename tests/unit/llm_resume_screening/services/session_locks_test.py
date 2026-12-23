import asyncio
import gc
from typing import Any

import pytest

from llm_resume_screening.api.errors import SESSION_NOT_FOUND_MESSAGE, AppError
from llm_resume_screening.services.session_locks import SessionLocks
from tests.shared.factories.domain import SessionFactory

WAIT_TIMEOUT = 1  # seconds; a broken lock fails a test instead of hanging it


@pytest.fixture
def locks() -> SessionLocks:
    return SessionLocks()


async def test_yields_the_fresh_session_from_the_repository(locks: SessionLocks, repo: Any) -> None:
    fresh = SessionFactory.build()
    repo.get_session.return_value = fresh

    async with locks.hold(repo, fresh.id) as held:
        assert held is fresh

    repo.get_session.assert_awaited_once_with(fresh.id)


async def test_missing_session_is_not_found_and_releases_the_lock(locks: SessionLocks, repo: Any) -> None:
    repo.get_session.return_value = None

    with pytest.raises(AppError) as info:
        async with locks.hold(repo, "gone"):
            pytest.fail("the body must not run")

    assert (info.value.status_code, info.value.code, info.value.message) == (
        404,
        "session_not_found",
        SESSION_NOT_FOUND_MESSAGE,
    )
    repo.get_session.return_value = SessionFactory.build()
    async with asyncio.timeout(WAIT_TIMEOUT), locks.hold(repo, "gone"):
        pass


async def test_holders_of_the_same_session_run_one_after_the_other(locks: SessionLocks, repo: Any) -> None:
    repo.get_session.return_value = SessionFactory.build()
    log: list[str] = []
    first_in, release = asyncio.Event(), asyncio.Event()

    async def first() -> None:
        async with locks.hold(repo, "s"):
            log.append("first in")
            first_in.set()
            await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)
            log.append("first out")

    async def second() -> None:
        async with locks.hold(repo, "s"):
            log.append("second in")

    tasks = [asyncio.create_task(first())]
    await asyncio.wait_for(first_in.wait(), timeout=WAIT_TIMEOUT)
    tasks.append(asyncio.create_task(second()))
    await asyncio.sleep(0)  # give the second holder every chance to run early
    assert log == ["first in"]
    release.set()
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=WAIT_TIMEOUT)

    assert log == ["first in", "first out", "second in"]


async def test_different_sessions_do_not_block_each_other(locks: SessionLocks, repo: Any) -> None:
    repo.get_session.return_value = SessionFactory.build()
    a_in, release = asyncio.Event(), asyncio.Event()

    async def hold_a() -> None:
        async with locks.hold(repo, "a"):
            a_in.set()
            await asyncio.wait_for(release.wait(), timeout=WAIT_TIMEOUT)

    task = asyncio.create_task(hold_a())
    await asyncio.wait_for(a_in.wait(), timeout=WAIT_TIMEOUT)

    async with asyncio.timeout(WAIT_TIMEOUT), locks.hold(repo, "b"):
        pass

    release.set()
    await asyncio.wait_for(task, timeout=WAIT_TIMEOUT)


async def test_lock_is_released_after_an_exception_in_the_body(locks: SessionLocks, repo: Any) -> None:
    repo.get_session.return_value = SessionFactory.build()

    with pytest.raises(RuntimeError, match="boom"):
        async with locks.hold(repo, "s"):
            raise RuntimeError("boom")

    async with asyncio.timeout(WAIT_TIMEOUT), locks.hold(repo, "s"):
        pass


async def test_the_lock_dictionary_drops_a_lock_nobody_uses(locks: SessionLocks, repo: Any) -> None:
    repo.get_session.return_value = SessionFactory.build()

    async with locks.hold(repo, "s"):
        assert len(locks._locks) == 1
    gc.collect()

    assert len(locks._locks) == 0
