import json

import pytest

from llm_resume_screening.api.errors import AppError, app_error_handler, llm_error_handler, llm_error_to_app_error
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError


@pytest.mark.parametrize(
    ("headers", "expected_retry"),
    [({"Retry-After": "7"}, "7"), (None, None)],
)
async def test_handler_returns_spec_body_and_optional_headers(mocker, headers, expected_retry):
    error = AppError(503, "llm_rate_limited", "slow down", headers)

    response = await app_error_handler(mocker.Mock(), error)

    assert response.status_code == 503
    assert json.loads(bytes(response.body)) == {"detail": {"code": "llm_rate_limited", "message": "slow down"}}
    assert response.headers.get("Retry-After") == expected_retry


def test_app_error_keeps_fields():
    error = AppError(409, "no_vacancy", "msg")

    assert (error.status_code, error.code, error.message, error.headers) == (409, "no_vacancy", "msg", None)


@pytest.mark.parametrize(
    "error", [ExtractionFailedError("no valid extraction"), LlmProviderError("bad"), LlmTransientError("5xx")]
)
def test_llm_failures_map_to_502_llm_failed(error):
    app_error = llm_error_to_app_error(error)

    assert (app_error.status_code, app_error.code, app_error.message) == (502, "llm_failed", str(error))
    assert app_error.headers is None


@pytest.mark.parametrize(("seconds", "retry_after"), [(7.2, "8"), (7.0, "7"), (0.2, "1"), (0, "1"), (None, None)])
def test_rate_limit_maps_to_503_with_retry_after(seconds, retry_after):
    error = LlmRateLimitError(seconds)

    app_error = llm_error_to_app_error(error)

    assert (app_error.status_code, app_error.code, app_error.message) == (503, "llm_rate_limited", str(error))
    assert (app_error.headers or {}).get("Retry-After") == retry_after


async def test_llm_error_handler_renders_the_mapped_error(mocker):
    response = await llm_error_handler(mocker.Mock(), LlmRateLimitError(7.2))

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "8"
    assert json.loads(bytes(response.body))["detail"]["code"] == "llm_rate_limited"
