"""OpenAI-compatible provider adapter; see specs/resume-screening-prototype/SPEC.md section 7.1."""

import httpx
from openai import APIError, AsyncOpenAI, RateLimitError
from openai.types.chat import ChatCompletionSystemMessageParam, ChatCompletionUserMessageParam
from openai.types.shared_params import ResponseFormatJSONSchema
from openai.types.shared_params.response_format_json_schema import JSONSchema

from llm_resume_screening.config import Settings
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmRequest

EMPTY_RESPONSE = "empty response"


def _retry_after_seconds(error: RateLimitError) -> float | None:
    try:
        return float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


class OpenAiCompatibleClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._sdk = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=settings.llm_timeout_seconds,
            max_retries=0,
            http_client=http_client,  # type: ignore[arg-type]  # SDK stubs expect httpx2
        )

    @property
    def model(self) -> str:
        return self._settings.llm_model

    async def complete_json(self, request: LlmRequest) -> str:
        try:
            completion = await self._sdk.chat.completions.create(
                model=self._settings.llm_model,
                messages=[
                    ChatCompletionSystemMessageParam(role="system", content=request.system),
                    ChatCompletionUserMessageParam(role="user", content=request.user),
                ],
                response_format=ResponseFormatJSONSchema(
                    type="json_schema",
                    json_schema=JSONSchema(name=request.schema_name, strict=True, schema=dict(request.schema)),
                ),
                reasoning_effort=self._settings.llm_reasoning_effort,
                max_completion_tokens=self._settings.llm_max_output_tokens,
            )
        except RateLimitError as error:
            raise LlmRateLimitError(_retry_after_seconds(error)) from error
        except APIError as error:
            raise LlmProviderError(str(error)) from error
        content = completion.choices[0].message.content if completion.choices else None
        if not content:
            raise LlmProviderError(EMPTY_RESPONSE)
        return str(content)
