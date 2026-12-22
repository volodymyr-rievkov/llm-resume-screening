from types import SimpleNamespace

import httpx
import openai
import pytest

from llm_resume_screening.llm import openai_client
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.llm.openai_client import OpenAiCompatibleClient
from tests.shared.factories.llm import LlmRequestFactory
from tests.shared.factories.settings import SettingsFactory


def completion(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def http_response(status: int, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, headers=headers, request=httpx.Request("POST", "http://test"))


@pytest.fixture
def settings():
    return SettingsFactory.build()


@pytest.fixture
def sdk_class(mocker):
    return mocker.patch.object(openai_client, "AsyncOpenAI")


@pytest.fixture
def create(sdk_class, mocker):
    create_mock = mocker.AsyncMock(return_value=completion("{}"))
    sdk_class.return_value.chat.completions.create = create_mock
    return create_mock


def test_model_property_returns_configured_model(sdk_class, settings):
    assert OpenAiCompatibleClient(settings).model == settings.llm_model


def test_sdk_client_built_from_settings_without_retries(sdk_class, settings):
    http_client = httpx.AsyncClient()

    OpenAiCompatibleClient(settings, http_client=http_client)

    sdk_class.assert_called_once_with(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
        http_client=http_client,
    )


def test_http_client_defaults_to_none(sdk_class, settings):
    OpenAiCompatibleClient(settings)

    assert sdk_class.call_args.kwargs["http_client"] is None


async def test_complete_json_sends_exact_kwargs_and_returns_content(create, settings):
    create.return_value = completion('{"a": 1}')
    request = LlmRequestFactory.build()

    result = await OpenAiCompatibleClient(settings).complete_json(request)

    assert result == '{"a": 1}'
    create.assert_awaited_once_with(
        model=settings.llm_model,
        messages=[
            {"role": "system", "content": request.system},
            {"role": "user", "content": request.user},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": request.schema_name, "strict": True, "schema": request.schema},
        },
        reasoning_effort=settings.llm_reasoning_effort,
        max_completion_tokens=settings.llm_max_output_tokens,
    )


@pytest.mark.parametrize("response", [completion(None), completion(""), SimpleNamespace(choices=[])])
async def test_empty_response_raises_provider_error(create, settings, response):
    create.return_value = response

    with pytest.raises(LlmProviderError, match="empty response"):
        await OpenAiCompatibleClient(settings).complete_json(LlmRequestFactory.build())


@pytest.mark.parametrize(
    ("headers", "expected"),
    [({"retry-after": "7"}, 7.0), ({}, None), ({"retry-after": "abc"}, None)],
)
async def test_rate_limit_error_carries_retry_after(create, settings, headers, expected):
    create.side_effect = openai.RateLimitError("slow", response=http_response(429, headers), body=None)  # type: ignore[arg-type]

    with pytest.raises(LlmRateLimitError) as caught:
        await OpenAiCompatibleClient(settings).complete_json(LlmRequestFactory.build())

    assert caught.value.retry_after_seconds == expected


@pytest.mark.parametrize(
    "error",
    [
        openai.InternalServerError("boom", response=http_response(500), body=None),  # type: ignore[arg-type]
        openai.APIConnectionError(request=httpx.Request("POST", "http://test")),  # type: ignore[arg-type]
    ],
)
async def test_other_api_errors_become_provider_error(create, settings, error):
    create.side_effect = error

    with pytest.raises(LlmProviderError):
        await OpenAiCompatibleClient(settings).complete_json(LlmRequestFactory.build())
