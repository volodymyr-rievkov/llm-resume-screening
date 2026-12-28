"""Running extractions, one per session; see specs/resume-screening-prototype/SPEC.md section 8.9."""

import asyncio
from collections.abc import Coroutine
from typing import Any

from llm_resume_screening.services.errors import AppError, ErrorCode


class ExtractionRegistry:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._cancelled: set[asyncio.Task[Any]] = set()  # stopped by `cancel`

    def is_running(self, session_id: str) -> bool:
        return session_id in self._tasks

    async def run[T](self, session_id: str, work: Coroutine[Any, Any, T]) -> T:
        if self.is_running(session_id):
            work.close()
            raise AppError(ErrorCode.EXTRACTION_RUNNING)
        task = asyncio.create_task(work)
        self._tasks[session_id] = task
        task.add_done_callback(lambda _task: self._tasks.pop(session_id))
        try:
            return await task  # cancelling the caller cancels the task too
        except asyncio.CancelledError:
            caller = asyncio.current_task()
            if task in self._cancelled and not (caller and caller.cancelling()):
                raise AppError(ErrorCode.SESSION_NOT_FOUND) from None
            raise
        finally:
            self._cancelled.discard(task)

    async def cancel(self, session_id: str) -> None:
        """Cancel the session's extraction and wait until it has ended."""
        if task := self._tasks.get(session_id):
            self._cancelled.add(task)
            task.cancel()
            await asyncio.wait([task])
