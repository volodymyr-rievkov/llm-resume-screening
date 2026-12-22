import pytest

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.llm.rate_limit import call_with_rate_limit
from tests.shared.factories.llm import LlmProfileFactory, LlmRequestFactory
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

    result = await call_with_rate_limit(client, request, LlmProfileFactory.build(), sleep)

    assert result == "ok"
    assert sleeps == []
    assert client.requests == [request]


async def test_waits_retry_after_then_succeeds(sleep, sleeps):
    client = FakeLlmClient([LlmRateLimitError(7.0), "ok"])

    result = await call_with_rate_limit(client, LlmRequestFactory.build(), LlmProfileFactory.build(), sleep)

    assert result == "ok"
    assert sleeps == [7.0]
    assert len(client.requests) == 2


async def test_waits_default_when_retry_after_is_none(sleep, sleeps):
    profile = LlmProfileFactory.build()
    client = FakeLlmClient([LlmRateLimitError(None), "ok"])

    await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [profile.rate_limit_default_wait_seconds]


async def test_succeeds_after_exactly_max_waits(sleep, sleeps):
    profile = LlmProfileFactory.build()
    waits = profile.rate_limit_max_waits
    client = FakeLlmClient([*[LlmRateLimitError(1.0)] * waits, "ok"])

    result = await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert result == "ok"
    assert len(sleeps) == waits


async def test_reraises_last_error_after_max_waits(sleep, sleeps):
    profile = LlmProfileFactory.build()
    waits = profile.rate_limit_max_waits
    last = LlmRateLimitError(2.0)
    client = FakeLlmClient([*[LlmRateLimitError(1.0)] * waits, last])

    with pytest.raises(LlmRateLimitError) as raised:
        await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert raised.value is last
    assert len(sleeps) == waits
    assert len(client.requests) == waits + 1


async def test_zero_max_waits_raises_at_once(sleep, sleeps):
    profile = LlmProfileFactory.build(rate_limit_max_waits=0)
    client = FakeLlmClient([LlmRateLimitError(1.0)])

    with pytest.raises(LlmRateLimitError):
        await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == []
    assert len(client.requests) == 1


async def test_provider_error_propagates_without_sleeping(sleep, sleeps):
    client = FakeLlmClient([LlmProviderError("boom")])

    with pytest.raises(LlmProviderError, match="boom"):
        await call_with_rate_limit(client, LlmRequestFactory.build(), LlmProfileFactory.build(), sleep)

    assert sleeps == []


async def test_retry_after_above_cap_raises_at_once(sleep, sleeps):
    profile = LlmProfileFactory.build()
    error = LlmRateLimitError(profile.rate_limit_max_wait_seconds + 1)
    client = FakeLlmClient([error, "ok"])

    with pytest.raises(LlmRateLimitError) as raised:
        await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert raised.value is error
    assert sleeps == []
    assert len(client.requests) == 1


async def test_retry_after_equal_to_cap_waits(sleep, sleeps):
    profile = LlmProfileFactory.build()
    client = FakeLlmClient([LlmRateLimitError(profile.rate_limit_max_wait_seconds), "ok"])

    result = await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert result == "ok"
    assert sleeps == [profile.rate_limit_max_wait_seconds]


async def test_default_wait_above_cap_still_waits(sleep, sleeps):
    profile = LlmProfileFactory.build(rate_limit_default_wait_seconds=60, rate_limit_max_wait_seconds=5)
    client = FakeLlmClient([LlmRateLimitError(None), "ok"])

    await call_with_rate_limit(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [60]
