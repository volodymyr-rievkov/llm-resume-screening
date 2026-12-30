"""OpenAI-compatible provider adapter; see docs/specs/resume-screening-prototype/SPEC.md section 7.1."""

import math

import httpx2
from openai import (
    APIConnectionError,
    APIError,
    APIResponseValidationError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
)
from openai.types.chat import ChatCompletion, ChatCompletionSystemMessageParam, ChatCompletionUserMessageParam
from openai.types.shared_params import ResponseFormatJSONSchema
from openai.types.shared_params.response_format_json_schema import JSONSchema

from llm_resume_screening.config import LlmProfile
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmRequest, LlmTransientError

EMPTY_RESPONSE = "empty response"
CUT_RESPONSE = "response was cut by the output token limit"
UNFINISHED_RESPONSE = "response did not finish normally: {finish_reason}"
PROVIDER_TIMEOUT_MESSAGE = "The AI provider did not respond in time."
PROVIDER_UNREACHABLE_MESSAGE = "Could not reach the AI provider."
PROVIDER_UNAVAILABLE_MESSAGE = "The AI provider is unavailable (HTTP {status})."
PROVIDER_AUTH_MESSAGE = "The AI provider rejected the API key (HTTP {status})."
PROVIDER_REJECTED_MESSAGE = "The AI provider rejected the request (HTTP {status})."
PROVIDER_INVALID_RESPONSE_MESSAGE = "The AI provider sent an invalid response."
PROVIDER_FAILED_MESSAGE = "The AI provider request failed."


def _retry_after_seconds(error: RateLimitError) -> float | None:
    try:
        value = float(error.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


# Checked in order: the SDK's timeout error subclasses its connection error.
_ERROR_MESSAGES: tuple[tuple[tuple[type[APIError], ...], type[LlmProviderError], str], ...] = (
    ((APITimeoutError,), LlmProviderError, PROVIDER_TIMEOUT_MESSAGE),
    ((APIConnectionError,), LlmTransientError, PROVIDER_UNREACHABLE_MESSAGE),
    ((InternalServerError,), LlmTransientError, PROVIDER_UNAVAILABLE_MESSAGE),
    ((AuthenticationError, PermissionDeniedError), LlmProviderError, PROVIDER_AUTH_MESSAGE),
    ((APIStatusError,), LlmProviderError, PROVIDER_REJECTED_MESSAGE),
    ((APIResponseValidationError,), LlmProviderError, PROVIDER_INVALID_RESPONSE_MESSAGE),
)


def _provider_error(error: APIError) -> LlmProviderError:
    """Map an SDK error to a fixed message; the provider's own text is never used."""
    for types, raised, message in _ERROR_MESSAGES:
        if isinstance(error, types):
            return raised(message.format(status=getattr(error, "status_code", None)))
    return LlmProviderError(PROVIDER_FAILED_MESSAGE)


def _content_of(completion: ChatCompletion) -> str:
    if not completion.choices:
        raise LlmProviderError(EMPTY_RESPONSE)
    choice = completion.choices[0]
    if choice.finish_reason == "length":
        raise LlmProviderError(CUT_RESPONSE)
    if choice.finish_reason != "stop":
        raise LlmProviderError(UNFINISHED_RESPONSE.format(finish_reason=choice.finish_reason))
    if not choice.message.content:
        raise LlmProviderError(EMPTY_RESPONSE)
    return choice.message.content


class OpenAiCompatibleClient:
    def __init__(self, profile: LlmProfile, http_client: httpx2.AsyncClient | None = None) -> None:
        self._profile = profile
        self._sdk = AsyncOpenAI(
            base_url=profile.base_url,
            api_key=profile.api_key.get_secret_value(),
            timeout=profile.timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )

    @property
    def model(self) -> str:
        return self._profile.model

    async def complete_json(self, request: LlmRequest) -> str:
        try:
            completion = await self._sdk.chat.completions.create(
                model=self._profile.model,
                messages=[
                    ChatCompletionSystemMessageParam(role="system", content=request.system),
                    ChatCompletionUserMessageParam(role="user", content=request.user),
                ],
                response_format=ResponseFormatJSONSchema(
                    type="json_schema",
                    json_schema=JSONSchema(name=request.schema_name, strict=True, schema=dict(request.schema)),
                ),
                reasoning_effort=self._profile.reasoning_effort,
                max_completion_tokens=self._profile.max_output_tokens,
            )
        except RateLimitError as error:
            raise LlmRateLimitError(_retry_after_seconds(error)) from error
        except APIError as error:
            raise _provider_error(error) from error
        return _content_of(completion)
