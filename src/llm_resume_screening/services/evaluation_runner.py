"""Background evaluation of a session's resumes; see specs/resume-screening-prototype/SPEC.md section 8.5."""

import asyncio
import contextlib
from collections.abc import Sequence

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Requirement, Resume, ResumeStatus
from llm_resume_screening.llm.client import LlmProviderClient
from llm_resume_screening.llm.retry import Sleep
from llm_resume_screening.services.resume_evaluator import EvaluationOutcome, evaluate_resume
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
        self._tasks: dict[str, asyncio.Task[bool]] = {}
        self._restart_requests: set[str] = set()

    def start(self, session_id: str) -> None:
        if session_id in self._tasks:
            self._restart_requests.add(session_id)  # the running task may be ending and miss new work
            return
        task = asyncio.create_task(self._run(session_id))
        self._tasks[session_id] = task
        task.add_done_callback(lambda done: self._on_done(session_id, done))

    def _on_done(self, session_id: str, task: asyncio.Task[bool]) -> None:
        self._tasks.pop(session_id, None)
        restart = session_id in self._restart_requests
        self._restart_requests.discard(session_id)
        stopped_by_rate_limit = not task.cancelled() and task.exception() is None and task.result()
        if restart and not task.cancelled() and not stopped_by_rate_limit:
            self.start(session_id)

    def is_running(self, session_id: str) -> bool:
        return session_id in self._tasks

    async def cancel(self, session_id: str) -> None:
        self._restart_requests.discard(session_id)
        if (task := self._tasks.get(session_id)) is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await self._repo.reset_processing(session_id)  # a worker cancelled during its status write could not

    async def cancel_all(self) -> None:
        self._restart_requests.clear()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def wait(self, session_id: str) -> None:
        if (task := self._tasks.get(session_id)) is not None:
            await task

    async def _run(self, session_id: str) -> bool:
        """Evaluate the session's pending resumes; True when the batch stopped for a rate limit."""
        session = await self._repo.get_session(session_id)
        if session is None or not session.requirements_approved:
            return False
        requirements = [r for r in await self._repo.list_requirements(session_id) if r.included]
        stop = asyncio.Event()
        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(self._settings.evaluation_llm_max_concurrency):
                    group.create_task(self._worker(session_id, requirements, stop))
        except Exception:
            with contextlib.suppress(Exception):
                await self._repo.reset_processing(session_id)
            raise
        return stop.is_set()

    async def _worker(self, session_id: str, requirements: Sequence[Requirement], stop: asyncio.Event) -> None:
        while not stop.is_set() and (resume := await self._repo.claim_next_pending(session_id)) is not None:
            await self._process(resume, requirements, stop)

    async def _process(self, resume: Resume, requirements: Sequence[Requirement], stop: asyncio.Event) -> None:
        try:
            outcome = await self._evaluate(resume, requirements, stop)
            model = await self._save_ratings(resume.id, outcome)
            if outcome.error is None:
                await self._repo.set_resume_status(resume.id, ResumeStatus.DONE, model=model)
                return
        except Exception:  # noqa: BLE001 - any failure of one resume must not stop the batch
            await self._repo.set_resume_status(resume.id, ResumeStatus.FAILED, error=UNEXPECTED_ERROR_MESSAGE)
        except asyncio.CancelledError:
            await self._repo.set_resume_status(resume.id, ResumeStatus.PENDING)
            raise
        else:  # outside the handlers: a failure to record this status ends the task
            await self._repo.set_resume_status(resume.id, ResumeStatus.FAILED, error=outcome.error, model=model)

    async def _evaluate(
        self, resume: Resume, requirements: Sequence[Requirement], stop: asyncio.Event
    ) -> EvaluationOutcome:
        rated = await self._repo.list_rated_requirement_ids(resume.id)
        missing = [r for r in requirements if r.id not in rated]
        outcome = await evaluate_resume(self._client, missing, resume.text, self._settings, self._sleep)
        if outcome.rate_limited:
            stop.set()  # before the results are written, so no other worker claims during the writes
        return outcome

    async def _save_ratings(self, resume_id: int, outcome: EvaluationOutcome) -> str | None:
        """Store the usable ratings; return the model to record, None when there are none."""
        if not outcome.ratings:
            return None
        await self._repo.save_ratings(resume_id, outcome.ratings)
        return self._client.model
