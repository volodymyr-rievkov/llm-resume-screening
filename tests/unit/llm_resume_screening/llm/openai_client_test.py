from types import SimpleNamespace

import httpx2
import openai
import pytest

from llm_resume_screening.llm import openai_client
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.llm.openai_client import (
    CUT_RESPONSE,
    EMPTY_RESPONSE,
    UNFINISHED_RESPONSE,
    OpenAiCompatibleClient,
)
from tests.shared.factories.llm import LlmProfileFactory, LlmRequestFactory


def completion(content: str | None, finish_reason: str = "stop") -> SimpleNamespace:
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice])


def http_response(status: int, headers: dict[str, str] | None = None) -> httpx2.Response:
    return httpx2.Response(status, headers=headers, request=httpx2.Request("POST", "http://test"))


@pytest.fixture
def profile():
    return LlmProfileFactory.build(model="custom/model", max_output_tokens=777, timeout_seconds=33)


@pytest.fixture
def sdk_class(mocker):
    return mocker.patch.object(openai_client, "AsyncOpenAI")


@pytest.fixture
def create(sdk_class, mocker):
    create_mock = mocker.AsyncMock(return_value=completion("{}"))
    sdk_class.return_value.chat.completions.create = create_mock
    return create_mock


def test_model_property_returns_configured_model(sdk_class, profile):
    assert OpenAiCompatibleClient(profile).model == profile.model


def test_sdk_client_built_from_profile_without_retries(sdk_class, profile):
    http_client = httpx2.AsyncClient()

    OpenAiCompatibleClient(profile, http_client=http_client)

    sdk_class.assert_called_once_with(
        base_url=profile.base_url,
        api_key=profile.api_key.get_secret_value(),
        timeout=profile.timeout_seconds,
        max_retries=0,
        http_client=http_client,
    )


def test_http_client_defaults_to_none(sdk_class, profile):
    OpenAiCompatibleClient(profile)

    assert sdk_class.call_args.kwargs["http_client"] is None


async def test_complete_json_sends_exact_kwargs_and_returns_content(create, profile):
    create.return_value = completion('{"a": 1}')
    request = LlmRequestFactory.build()

    result = await OpenAiCompatibleClient(profile).complete_json(request)

    assert result == '{"a": 1}'
    create.assert_awaited_once_with(
        model=profile.model,
        messages=[
            {"role": "system", "content": request.system},
            {"role": "user", "content": request.user},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {"name": request.schema_name, "strict": True, "schema": request.schema},
        },
        reasoning_effort=profile.reasoning_effort,
        max_completion_tokens=profile.max_output_tokens,
    )


@pytest.mark.parametrize("response", [completion(None), completion(""), SimpleNamespace(choices=[])])
async def test_empty_response_raises_provider_error(create, profile, response):
    create.return_value = response

    with pytest.raises(LlmProviderError, match=EMPTY_RESPONSE):
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())


async def test_cut_response_raises_provider_error_even_with_content(create, profile):
    create.return_value = completion('{"partial', finish_reason="length")

    with pytest.raises(LlmProviderError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert str(caught.value) == CUT_RESPONSE


@pytest.mark.parametrize("finish_reason", ["content_filter", "tool_calls"])
async def test_unfinished_response_raises_provider_error(create, profile, finish_reason):
    create.return_value = completion("{}", finish_reason=finish_reason)

    with pytest.raises(LlmProviderError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert str(caught.value) == UNFINISHED_RESPONSE.format(finish_reason=finish_reason)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [({"retry-after": "7"}, 7.0), ({}, None), ({"retry-after": "abc"}, None)],
)
async def test_rate_limit_error_carries_retry_after(create, profile, headers, expected):
    create.side_effect = openai.RateLimitError("slow", response=http_response(429, headers), body=None)

    with pytest.raises(LlmRateLimitError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert caught.value.retry_after_seconds == expected


@pytest.mark.parametrize(
    "error",
    [
        openai.APIConnectionError(request=httpx2.Request("POST", "http://test")),
        openai.InternalServerError("boom", response=http_response(500), body=None),
        openai.InternalServerError("busy", response=http_response(503), body=None),
    ],
    ids=["connection", "500", "503"],
)
async def test_connection_and_server_errors_become_transient_error(create, profile, error):
    create.side_effect = error

    with pytest.raises(LlmTransientError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert str(caught.value) == str(error)


async def test_timeout_becomes_plain_provider_error(create, profile):
    error = openai.APITimeoutError(request=httpx2.Request("POST", "http://test"))
    create.side_effect = error

    with pytest.raises(LlmProviderError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert not isinstance(caught.value, LlmTransientError)
    assert str(caught.value) == str(error)


@pytest.mark.parametrize(
    "error",
    [
        openai.BadRequestError("bad", response=http_response(400), body=None),
        openai.AuthenticationError("denied", response=http_response(401), body=None),
    ],
    ids=["400", "401"],
)
async def test_client_errors_become_plain_provider_error(create, profile, error):
    create.side_effect = error

    with pytest.raises(LlmProviderError) as caught:
        await OpenAiCompatibleClient(profile).complete_json(LlmRequestFactory.build())

    assert not isinstance(caught.value, LlmTransientError)
    assert str(caught.value) == str(error)
