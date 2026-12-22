import pytest

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.llm.retry import call_with_retries
from tests.shared.factories.llm import LlmProfileFactory, LlmRequestFactory
from tests.shared.fake_llm import FakeLlmClient


@pytest.fixture
def profile():
    return LlmProfileFactory.build(max_retries=2, retry_wait_seconds=5)


async def test_success_first_time_does_not_sleep(sleep, sleeps, profile):
    client = FakeLlmClient(["ok"])
    request = LlmRequestFactory.build()

    result = await call_with_retries(client, request, profile, sleep)

    assert result == "ok"
    assert sleeps == []
    assert client.requests == [request]


async def test_rate_limit_hint_below_wait_sleeps_hint(sleep, sleeps, profile):
    client = FakeLlmClient([LlmRateLimitError(3.0), "ok"])

    result = await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert result == "ok"
    assert sleeps == [3.0]
    assert len(client.requests) == 2


async def test_rate_limit_hint_equal_to_wait_sleeps_wait(sleep, sleeps, profile):
    client = FakeLlmClient([LlmRateLimitError(profile.retry_wait_seconds), "ok"])

    await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [profile.retry_wait_seconds]


async def test_rate_limit_hint_zero_sleeps_zero(sleep, sleeps, profile):
    client = FakeLlmClient([LlmRateLimitError(0), "ok"])

    await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [0]


async def test_rate_limit_hint_above_wait_raises_at_once(sleep, sleeps, profile):
    error = LlmRateLimitError(6.0)
    client = FakeLlmClient([error, "ok"])

    with pytest.raises(LlmRateLimitError, match=r"in 6 s\.") as raised:
        await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert raised.value is error
    assert sleeps == []
    assert len(client.requests) == 1


async def test_rate_limit_without_hint_sleeps_wait(sleep, sleeps, profile):
    client = FakeLlmClient([LlmRateLimitError(None), "ok"])

    await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [profile.retry_wait_seconds]


async def test_transient_error_sleeps_wait_then_succeeds(sleep, sleeps, profile):
    client = FakeLlmClient([LlmTransientError("503"), "ok"])

    result = await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert result == "ok"
    assert sleeps == [profile.retry_wait_seconds]


async def test_plain_provider_error_propagates_without_sleeping(sleep, sleeps, profile):
    client = FakeLlmClient([LlmProviderError("boom"), "ok"])

    with pytest.raises(LlmProviderError, match="boom"):
        await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == []
    assert len(client.requests) == 1


async def test_transient_and_rate_limit_share_one_budget(sleep, sleeps, profile):
    client = FakeLlmClient([LlmTransientError("503"), LlmRateLimitError(1.0), "ok"])

    result = await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert result == "ok"
    assert len(client.requests) == 3
    assert sleeps == [profile.retry_wait_seconds, 1.0]


async def test_transient_errors_beyond_budget_raise_the_last(sleep, sleeps, profile):
    last = LlmTransientError("third")
    client = FakeLlmClient([LlmTransientError("first"), LlmTransientError("second"), last])

    with pytest.raises(LlmTransientError) as raised:
        await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert raised.value is last
    assert sleeps == [profile.retry_wait_seconds, profile.retry_wait_seconds]


async def test_rate_limits_beyond_budget_raise_the_last_with_its_message(sleep, sleeps, profile):
    client = FakeLlmClient([LlmRateLimitError(1.0), LlmRateLimitError(1.0), LlmRateLimitError(2.0)])

    with pytest.raises(LlmRateLimitError, match=r"in 2 s\.\Z"):
        await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == [1.0, 1.0]
    assert len(client.requests) == 3


@pytest.mark.parametrize("error", [LlmRateLimitError(1.0), LlmTransientError("503")])
async def test_zero_max_retries_raises_first_retryable_error(sleep, sleeps, error):
    profile = LlmProfileFactory.build(max_retries=0)
    client = FakeLlmClient([error, "ok"])

    with pytest.raises(type(error)):
        await call_with_retries(client, LlmRequestFactory.build(), profile, sleep)

    assert sleeps == []
    assert len(client.requests) == 1
