"""Wait-and-retry on provider 429s; see specs/resume-screening-prototype/SPEC.md section 7.1."""

import asyncio
from collections.abc import Awaitable, Callable

from llm_resume_screening.config import LlmProfile
from llm_resume_screening.llm.client import LlmProviderClient, LlmRateLimitError, LlmRequest

type Sleep = Callable[[float], Awaitable[None]]


async def call_with_rate_limit(
    client: LlmProviderClient,
    request: LlmRequest,
    profile: LlmProfile,
    sleep: Sleep = asyncio.sleep,
) -> str:
    waits = 0
    while True:
        try:
            return await client.complete_json(request)
        except LlmRateLimitError as error:
            hint = error.retry_after_seconds
            if hint is not None and hint > profile.rate_limit_max_wait_seconds:
                raise
            if waits >= profile.rate_limit_max_waits:
                raise
            waits += 1
            await sleep(hint or profile.rate_limit_default_wait_seconds)
