import pytest

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.llm.rate_limit import call_with_rate_limit
from tests.shared.factories.llm import LlmRequestFactory
from tests.shared.factories.settings import SettingsFactory
from tests.shared.fake_llm import FakeLlmClient


@pytest.fixture
def sleeps():
    return []


@pytest.fixture
def sleep(sleeps):
    async def record(seconds: float) -> None:
        sleeps.append(seconds)

    return record


async def test_success_first_time_does_not_sleep(sleep, sleeps):
    client = FakeLlmClient(["ok"])
    request = LlmRequestFactory.build()

    result = await call_with_rate_limit(client, request, SettingsFactory.build(), sleep)

    assert result == "ok"
    assert sleeps == []
    assert client.requests == [request]


async def test_waits_retry_after_then_succeeds(sleep, sleeps):
    client = FakeLlmClient([LlmRateLimitError(7.0), "ok"])

    result = await call_with_rate_limit(client, LlmRequestFactory.build(), SettingsFactory.build(), sleep)

    assert result == "ok"
    assert sleeps == [7.0]
    assert len(client.requests) == 2


async def test_waits_default_when_retry_after_is_none(sleep, sleeps):
    settings = SettingsFactory.build()
    client = FakeLlmClient([LlmRateLimitError(None), "ok"])

    await call_with_rate_limit(client, LlmRequestFactory.build(), settings, sleep)

    assert sleeps == [settings.llm_rate_limit_default_wait_seconds]


async def test_succeeds_after_exactly_max_waits(sleep, sleeps):
    settings = SettingsFactory.build()
    waits = settings.llm_rate_limit_max_waits
    client = FakeLlmClient([*[LlmRateLimitError(1.0)] * waits, "ok"])

    result = await call_with_rate_limit(client, LlmRequestFactory.build(), settings, sleep)

    assert result == "ok"
    assert len(sleeps) == waits


async def test_reraises_last_error_after_max_waits(sleep, sleeps):
    settings = SettingsFactory.build()
    waits = settings.llm_rate_limit_max_waits
    last = LlmRateLimitError(2.0)
    client = FakeLlmClient([*[LlmRateLimitError(1.0)] * waits, last])

    with pytest.raises(LlmRateLimitError) as raised:
        await call_with_rate_limit(client, LlmRequestFactory.build(), settings, sleep)

    assert raised.value is last
    assert len(sleeps) == waits
    assert len(client.requests) == waits + 1


async def test_zero_max_waits_raises_at_once(sleep, sleeps):
    settings = SettingsFactory.build(llm_rate_limit_max_waits=0)
    client = FakeLlmClient([LlmRateLimitError(1.0)])

    with pytest.raises(LlmRateLimitError):
        await call_with_rate_limit(client, LlmRequestFactory.build(), settings, sleep)

    assert sleeps == []
    assert len(client.requests) == 1


async def test_provider_error_propagates_without_sleeping(sleep, sleeps):
    client = FakeLlmClient([LlmProviderError("boom")])

    with pytest.raises(LlmProviderError, match="boom"):
        await call_with_rate_limit(client, LlmRequestFactory.build(), SettingsFactory.build(), sleep)

    assert sleeps == []
