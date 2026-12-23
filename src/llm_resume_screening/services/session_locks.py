"""Per-session lock for changes; see specs/resume-screening-prototype/SPEC.md section 8.8."""

import asyncio
import weakref
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from llm_resume_screening.api.errors import SESSION_NOT_FOUND_MESSAGE, AppError
from llm_resume_screening.domain.models import Session
from llm_resume_screening.storage.repository import Repository


class SessionLocks:
    def __init__(self) -> None:
        self._locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()

    @asynccontextmanager
    async def hold(self, repo: Repository, session_id: str) -> AsyncIterator[Session]:
        lock = self._locks.get(session_id)
        if lock is None:
            lock = self._locks[session_id] = asyncio.Lock()
        async with lock:
            session = await repo.get_session(session_id)
            if session is None:
                raise AppError(404, "session_not_found", SESSION_NOT_FOUND_MESSAGE)
            yield session
