import json
from http import HTTPStatus

import pytest

from llm_resume_screening.api.errors import (
    EXTRACTION_ERROR_TYPES,
    HTTP_STATUS,
    app_error_handler,
    extraction_error_handler,
    llm_error_handler,
    llm_error_to_app_error,
)
from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError, LlmTransientError
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError
from llm_resume_screening.text.extraction import FileTooLargeError, UnreadableFileError, UnsupportedFormatError

STATUSES = {
    "session_not_found": 404,
    "requirement_not_found": 404,
    "resume_not_found": 404,
    "vacancy_exists": 409,
    "no_vacancy": 409,
    "requirements_locked": 409,
    "requirements_approved": 409,
    "requirements_not_approved": 409,
    "no_included_requirements": 409,
    "resume_processing": 409,
    "invalid_state": 409,
    "category_full": 409,
    "resume_limit_reached": 409,
    "file_too_large": 413,
    "unsupported_format": 415,
    "unreadable_file": 422,
    "text_too_short": 422,
    "text_too_long": 422,
    "invalid_requirement": 422,
    "llm_failed": 502,
    "llm_rate_limited": 503,
}


def test_every_code_has_a_status():
    assert set(HTTP_STATUS) == set(ErrorCode)


@pytest.mark.parametrize("code", list(ErrorCode))
def test_statuses_are_http_status_members(code):
    assert type(HTTP_STATUS[code]) is HTTPStatus


@pytest.mark.parametrize(("code", "status"), list(STATUSES.items()))
def test_status_per_code(code, status):
    assert HTTP_STATUS[ErrorCode(code)] == status


@pytest.mark.parametrize(
    ("headers", "expected_retry"),
    [({"Retry-After": "7"}, "7"), (None, None)],
)
async def test_handler_returns_spec_body_and_optional_headers(mocker, headers, expected_retry):
    error = AppError(ErrorCode.LLM_RATE_LIMITED, "slow down", headers)

    response = await app_error_handler(mocker.Mock(), error)

    assert response.status_code == 503
    assert json.loads(bytes(response.body)) == {"detail": {"code": "llm_rate_limited", "message": "slow down"}}
    assert response.headers.get("Retry-After") == expected_retry


def test_app_error_keeps_fields():
    error = AppError(ErrorCode.NO_VACANCY, "msg")

    assert (HTTP_STATUS[error.code], error.code, error.message, error.headers) == (409, "no_vacancy", "msg", None)


@pytest.mark.parametrize(
    ("error_type", "status", "code"),
    [
        (FileTooLargeError, 413, "file_too_large"),
        (UnsupportedFormatError, 415, "unsupported_format"),
        (UnreadableFileError, 422, "unreadable_file"),
    ],
)
async def test_extraction_error_handler_renders_the_error(mocker, error_type, status, code):
    response = await extraction_error_handler(mocker.Mock(), error_type("why"))

    assert error_type in EXTRACTION_ERROR_TYPES
    assert response.status_code == status
    assert json.loads(bytes(response.body)) == {"detail": {"code": code, "message": "why"}}


@pytest.mark.parametrize(
    "error", [ExtractionFailedError("no valid extraction"), LlmProviderError("bad"), LlmTransientError("5xx")]
)
def test_llm_failures_map_to_502_llm_failed(error):
    app_error = llm_error_to_app_error(error)

    assert (HTTP_STATUS[app_error.code], app_error.code, app_error.message) == (502, "llm_failed", str(error))
    assert app_error.headers is None


@pytest.mark.parametrize(("seconds", "retry_after"), [(7.2, "8"), (7.0, "7"), (0.2, "1"), (0, "1"), (None, None)])
def test_rate_limit_maps_to_503_with_retry_after(seconds, retry_after):
    error = LlmRateLimitError(seconds)

    app_error = llm_error_to_app_error(error)

    assert (HTTP_STATUS[app_error.code], app_error.code, app_error.message) == (503, "llm_rate_limited", str(error))
    assert (app_error.headers or {}).get("Retry-After") == retry_after


async def test_llm_error_handler_renders_the_mapped_error(mocker):
    response = await llm_error_handler(mocker.Mock(), LlmRateLimitError(7.2))

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "8"
    assert json.loads(bytes(response.body))["detail"]["code"] == "llm_rate_limited"
