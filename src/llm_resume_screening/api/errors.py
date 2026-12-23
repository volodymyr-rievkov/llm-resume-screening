"""Application error and its handler; see specs/resume-screening-prototype/SPEC.md section 10."""

import math
from collections.abc import Mapping

from fastapi import Request
from fastapi.responses import JSONResponse

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError

SESSION_NOT_FOUND_MESSAGE = "Session not found."


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, headers: Mapping[str, str] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


async def app_error_handler(_request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={"detail": {"code": error.code, "message": error.message}},
        headers=dict(error.headers) if error.headers else None,
    )


LLM_ERROR_TYPES = (ExtractionFailedError, LlmProviderError, LlmRateLimitError)


def llm_error_to_app_error(error: Exception) -> AppError:
    if isinstance(error, LlmRateLimitError):
        headers = None
        if error.retry_after_seconds is not None:
            headers = {"Retry-After": str(max(1, math.ceil(error.retry_after_seconds)))}
        return AppError(503, "llm_rate_limited", str(error), headers)
    return AppError(502, "llm_failed", str(error))


async def llm_error_handler(request: Request, error: Exception) -> JSONResponse:
    return await app_error_handler(request, llm_error_to_app_error(error))
