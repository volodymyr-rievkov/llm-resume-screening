import json

import pytest

from llm_resume_screening.api.errors import AppError, app_error_handler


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
