"""LLM client protocol and errors; see docs/specs/resume-screening-prototype/SPEC.md section 7.1."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

RATE_LIMIT_MESSAGE = "Rate limit reached. Try again in {seconds} s."
RATE_LIMIT_LATER_MESSAGE = "Rate limit reached. Try again later."


@dataclass(frozen=True, slots=True)
class LlmRequest:
    system: str
    user: str
    schema_name: str
    schema: Mapping[str, Any]


class LlmError(Exception):
    pass


class LlmRateLimitError(LlmError):
    def __init__(self, retry_after_seconds: float | None = None) -> None:
        if retry_after_seconds is None:
            message = RATE_LIMIT_LATER_MESSAGE
        else:
            message = RATE_LIMIT_MESSAGE.format(seconds=max(1, math.ceil(retry_after_seconds)))
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class LlmProviderError(LlmError):
    """Any other provider failure; the message is human-readable."""


class LlmTransientError(LlmProviderError):
    """A 5xx or connection failure (not a timeout); retried by `call_with_retries`."""


class LlmProviderClient(Protocol):
    @property
    def model(self) -> str: ...

    async def complete_json(self, request: LlmRequest) -> str:
        """Return the raw JSON text of the completion."""
        ...
