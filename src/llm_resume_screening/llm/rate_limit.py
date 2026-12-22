"""Wait-and-retry on provider 429s; see specs/resume-screening-prototype/SPEC.md section 7.1."""

import asyncio
from collections.abc import Awaitable, Callable

from llm_resume_screening.config import Settings
from llm_resume_screening.llm.client import LlmProviderClient, LlmRateLimitError, LlmRequest

type Sleep = Callable[[float], Awaitable[None]]


async def call_with_rate_limit(
    client: LlmProviderClient,
    request: LlmRequest,
    settings: Settings,
    sleep: Sleep = asyncio.sleep,
) -> str:
    waits = 0
    while True:
        try:
            return await client.complete_json(request)
        except LlmRateLimitError as error:
            if waits >= settings.llm_rate_limit_max_waits:
                raise
            waits += 1
            await sleep(error.retry_after_seconds or settings.llm_rate_limit_default_wait_seconds)
