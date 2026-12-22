import dataclasses

import pytest

from llm_resume_screening.llm.client import LlmError, LlmProviderClient, LlmProviderError, LlmRateLimitError
from tests.shared.factories.llm import LlmRequestFactory
from tests.shared.fake_llm import FakeLlmClient


def test_rate_limit_error_stores_retry_after():
    error = LlmRateLimitError(7.0)

    assert error.retry_after_seconds == 7.0
    assert isinstance(error, LlmError)


def test_rate_limit_error_retry_after_may_be_none():
    assert LlmRateLimitError(None).retry_after_seconds is None


def test_provider_error_is_llm_error_with_message():
    error = LlmProviderError("empty response")

    assert isinstance(error, LlmError)
    assert str(error) == "empty response"


def test_request_is_frozen():
    request = LlmRequestFactory.build()

    with pytest.raises(dataclasses.FrozenInstanceError):
        request.system = "other"  # type: ignore[misc]


async def test_fake_client_returns_responses_in_order_and_records_requests():
    first, second = LlmRequestFactory.build(), LlmRequestFactory.build()
    client: LlmProviderClient = FakeLlmClient(["one", "two"])

    assert await client.complete_json(first) == "one"
    assert await client.complete_json(second) == "two"
    assert client.requests == [first, second]  # type: ignore[attr-defined]
    assert client.model == "fake-model"


async def test_fake_client_raises_scripted_error():
    error = LlmRateLimitError(1.0)
    client = FakeLlmClient([error])

    with pytest.raises(LlmRateLimitError) as raised:
        await client.complete_json(LlmRequestFactory.build())

    assert raised.value is error


async def test_fake_client_raises_when_out_of_responses():
    client = FakeLlmClient([])

    with pytest.raises(AssertionError, match="FakeLlmClient: no responses left"):
        await client.complete_json(LlmRequestFactory.build())
