"""LLM client protocol and errors; see specs/resume-screening-prototype/SPEC.md section 7.1."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol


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
        super().__init__("rate limited")
        self.retry_after_seconds = retry_after_seconds


class LlmProviderError(LlmError):
    """Any other provider failure; the message is human-readable."""


class LlmProviderClient(Protocol):
    @property
    def model(self) -> str: ...

    async def complete_json(self, request: LlmRequest) -> str:
        """Return the raw JSON text of the completion."""
        ...
