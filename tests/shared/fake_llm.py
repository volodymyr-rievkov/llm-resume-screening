"""Scripted `LlmProviderClient` for unit and integration tests; see SPEC section 13."""

from collections.abc import Sequence

from llm_resume_screening.llm.client import LlmError, LlmRequest

OUT_OF_RESPONSES = "FakeLlmClient: no responses left"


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
