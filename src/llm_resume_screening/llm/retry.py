"""Wait-and-retry on provider 429s and transient errors; see specs/resume-screening-prototype/SPEC.md section 7.1."""

import asyncio
from collections.abc import Awaitable, Callable

from llm_resume_screening.config import LlmProfile
from llm_resume_screening.llm.client import (
    LlmError,
    LlmProviderClient,
    LlmRateLimitError,
    LlmRequest,
    LlmTransientError,
)

type Sleep = Callable[[float], Awaitable[None]]


def _wait_before_retry(error: Exception, profile: LlmProfile) -> float | None:
    """Seconds to wait before retrying, or None when the error is not retried."""
    if isinstance(error, LlmRateLimitError):
        hint = error.retry_after_seconds
        if hint is None:
            return profile.retry_wait_seconds
        return hint if hint <= profile.retry_wait_seconds else None
    if isinstance(error, LlmTransientError):
        return profile.retry_wait_seconds
    return None


async def call_with_retries(
    client: LlmProviderClient,
    request: LlmRequest,
    profile: LlmProfile,
    sleep: Sleep = asyncio.sleep,
) -> str:
    retries = 0
    while True:
        try:
            return await client.complete_json(request)
        except LlmError as error:
            wait = _wait_before_retry(error, profile)
            if wait is None or retries >= profile.max_retries:
                raise
        retries += 1
        await sleep(wait)
