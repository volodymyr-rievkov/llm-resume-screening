import json

import httpx2
import pytest

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.llm.openai_client import CUT_RESPONSE, OpenAiCompatibleClient
from tests.shared.factories.llm import LlmProfileFactory, LlmRequestFactory
from tests.shared.factories.settings import SettingsFactory


class Server:
    """MockTransport handler that records requests and replies with a fixed response."""

    def __init__(self, response: httpx2.Response) -> None:
        self.response = response
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.response


def chat_reply(content: str, finish_reason: str = "stop") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "c1",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": finish_reason,
                    "message": {"role": "assistant", "content": content},
                }
            ],
        },
    )


def build_client(server: Server):
    profile = SettingsFactory.build().extraction_llm
    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
    return OpenAiCompatibleClient(profile, http_client=http_client), profile


async def test_request_body_carries_schema_effort_and_messages():
    server = Server(chat_reply('{"ok": true}'))
    client, profile = build_client(server)
    request = LlmRequestFactory.build()

    result = await client.complete_json(request)

    body = json.loads(server.requests[0].content)
    assert result == '{"ok": true}'
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == request.schema_name
    assert body["reasoning_effort"] == profile.reasoning_effort
    assert body["max_completion_tokens"] == profile.max_output_tokens
    assert body["model"] == profile.model
    assert body["messages"] == [
        {"role": "system", "content": request.system},
        {"role": "user", "content": request.user},
    ]


async def test_rate_limit_response_maps_to_rate_limit_error_with_one_http_call():
    server = Server(httpx2.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "slow"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmRateLimitError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert caught.value.retry_after_seconds == 7.0
    assert len(server.requests) == 1


async def test_server_error_maps_to_transient_error_with_one_http_call():
    server = Server(httpx2.Response(500, json={"error": {"message": "boom"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmTransientError):
        await client.complete_json(LlmRequestFactory.build())

    assert len(server.requests) == 1


async def test_bad_request_maps_to_plain_provider_error_with_one_http_call():
    server = Server(httpx2.Response(400, json={"error": {"message": "bad"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmProviderError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert not isinstance(caught.value, LlmTransientError)
    assert len(server.requests) == 1


async def test_connect_error_maps_to_transient_error():
    attempts: list[httpx2.Request] = []

    def refuse(request: httpx2.Request) -> httpx2.Response:
        attempts.append(request)
        raise httpx2.ConnectError("refused", request=request)

    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(refuse))
    client = OpenAiCompatibleClient(LlmProfileFactory.build(), http_client=http_client)

    with pytest.raises(LlmTransientError):
        await client.complete_json(LlmRequestFactory.build())

    assert len(attempts) == 1


async def test_cut_response_maps_to_provider_error_with_one_http_call():
    server = Server(chat_reply('{"partial', finish_reason="length"))
    client, _ = build_client(server)

    with pytest.raises(LlmProviderError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert str(caught.value) == CUT_RESPONSE
    assert len(server.requests) == 1


async def test_auth_error_maps_to_fixed_message_without_provider_text():
    body = {"error": {"message": "Incorrect API key provided: sk-secret-123"}}
    server = Server(httpx2.Response(401, json=body))
    client, _ = build_client(server)

    with pytest.raises(LlmProviderError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert str(caught.value) == "The AI provider rejected the API key (HTTP 401)."
    assert "sk-secret" not in str(caught.value)


async def test_infinite_retry_after_is_dropped_with_one_http_call():
    server = Server(httpx2.Response(429, headers={"retry-after": "inf"}, json={"error": {"message": "slow"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmRateLimitError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert caught.value.retry_after_seconds is None
    assert len(server.requests) == 1
