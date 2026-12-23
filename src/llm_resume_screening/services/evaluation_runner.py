"""Background evaluation of a session's resumes; see specs/resume-screening-prototype/SPEC.md section 8.5."""

import asyncio
import contextlib
from collections.abc import Sequence

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Requirement, Resume, ResumeStatus
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.resume_evaluator import (
    EvaluationFailedError,
    EvaluationRateLimitedError,
    evaluate_resume,
)
from llm_resume_screening.storage.repository import Repository

UNEXPECTED_ERROR_MESSAGE = "Unexpected error during evaluation."


class EvaluationRunner:
    def __init__(
        self, repo: Repository, client: LlmProviderClient, settings: Settings, sleep: Sleep = asyncio.sleep
    ) -> None:
        self._repo = repo
        self._client = client
        self._settings = settings
        self._sleep = sleep
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def start(self, session_id: str) -> None:
        if session_id in self._tasks:
            return
        task = asyncio.create_task(self._run(session_id))
        self._tasks[session_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(session_id, None))

    def is_running(self, session_id: str) -> bool:
        return session_id in self._tasks

    async def cancel(self, session_id: str) -> None:
        if (task := self._tasks.get(session_id)) is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def cancel_all(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def wait(self, session_id: str) -> None:
        if (task := self._tasks.get(session_id)) is not None:
            await task

    async def _run(self, session_id: str) -> None:
        requirements = [r for r in await self._repo.list_requirements(session_id) if r.included]
        stop = asyncio.Event()
        async with asyncio.TaskGroup() as group:
            for _ in range(self._settings.evaluation_llm_max_concurrency):
                group.create_task(self._worker(session_id, requirements, stop))

    async def _worker(self, session_id: str, requirements: Sequence[Requirement], stop: asyncio.Event) -> None:
        while not stop.is_set() and (resume := await self._repo.claim_next_pending(session_id)) is not None:
            await self._process(resume, requirements, stop)

    async def _process(self, resume: Resume, requirements: Sequence[Requirement], stop: asyncio.Event) -> None:
        try:
            drafts = await evaluate_resume(self._client, requirements, resume.text, self._settings, self._sleep)
            await self._repo.save_ratings(resume.id, drafts)
            await self._repo.set_resume_status(resume.id, ResumeStatus.DONE, model=self._client.model)
        except EvaluationFailedError as error:
            if isinstance(error, EvaluationRateLimitedError):
                stop.set()
            await self._repo.set_resume_status(resume.id, ResumeStatus.FAILED, error=str(error))
        except Exception:  # noqa: BLE001 - any failure of one resume must not stop the batch
            await self._repo.set_resume_status(resume.id, ResumeStatus.FAILED, error=UNEXPECTED_ERROR_MESSAGE)
        except asyncio.CancelledError:
            await self._repo.set_resume_status(resume.id, ResumeStatus.PENDING)
            raise
