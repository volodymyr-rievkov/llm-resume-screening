import json

import httpx
import pytest

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.llm.openai_client import OpenAiCompatibleClient
from tests.shared.factories.llm import LlmRequestFactory
from tests.shared.factories.settings import SettingsFactory


class Server:
    """MockTransport handler that records requests and replies with a fixed response."""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response


def chat_reply(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "c1",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        },
    )


def build_client(server: Server):
    settings = SettingsFactory.build()
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(server))
    return OpenAiCompatibleClient(settings, http_client=http_client), settings


async def test_request_body_carries_schema_effort_and_messages():
    server = Server(chat_reply('{"ok": true}'))
    client, settings = build_client(server)
    request = LlmRequestFactory.build()

    result = await client.complete_json(request)

    body = json.loads(server.requests[0].content)
    assert result == '{"ok": true}'
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == request.schema_name
    assert body["reasoning_effort"] == settings.llm_reasoning_effort
    assert body["max_completion_tokens"] == settings.llm_max_output_tokens
    assert body["model"] == settings.llm_model
    assert body["messages"] == [
        {"role": "system", "content": request.system},
        {"role": "user", "content": request.user},
    ]


async def test_rate_limit_response_maps_to_rate_limit_error_with_one_http_call():
    server = Server(httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "slow"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmRateLimitError) as caught:
        await client.complete_json(LlmRequestFactory.build())

    assert caught.value.retry_after_seconds == 7.0
    assert len(server.requests) == 1


async def test_server_error_maps_to_provider_error_with_one_http_call():
    server = Server(httpx.Response(500, json={"error": {"message": "boom"}}))
    client, _ = build_client(server)

    with pytest.raises(LlmProviderError):
        await client.complete_json(LlmRequestFactory.build())

    assert len(server.requests) == 1
