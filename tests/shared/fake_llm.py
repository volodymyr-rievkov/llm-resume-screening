"""Scripted `LlmProviderClient` for unit and integration tests; see SPEC section 13."""

import asyncio
from collections.abc import Sequence

from llm_resume_screening.llm.client import LlmError, LlmRequest

OUT_OF_RESPONSES = "FakeLlmClient: no responses left"
GATE_SECONDS = 10  # a gate that is never opened fails the test instead of hanging it


class FakeLlmClient:
    model = "fake-model"

    def __init__(self, responses: Sequence[str | LlmError]) -> None:
        self._responses = list(responses)
        self.requests: list[LlmRequest] = []

    async def complete_json(self, request: LlmRequest) -> str:
        self.requests.append(request)
        if not self._responses:
            raise AssertionError(OUT_OF_RESPONSES)
        response = self._responses.pop(0)
        if isinstance(response, LlmError):
            raise response
        return response


class GatedLlmClient(FakeLlmClient):
    """Holds every call until `release` is set, so a request can be kept inside its LLM call."""

    def __init__(self, responses: Sequence[str | LlmError]) -> None:
        super().__init__(responses)
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def complete_json(self, request: LlmRequest) -> str:
        self.started.set()
        await asyncio.wait_for(self.release.wait(), GATE_SECONDS)
        return await super().complete_json(request)
