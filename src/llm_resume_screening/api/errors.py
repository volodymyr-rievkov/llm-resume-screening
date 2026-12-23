"""HTTP status per error code and exception handlers; see specs/resume-screening-prototype/SPEC.md section 10."""

import math
from collections.abc import Mapping
from http import HTTPStatus
from typing import Final

from fastapi import Request
from fastapi.responses import JSONResponse

from llm_resume_screening.llm.client import LlmProviderError, LlmRateLimitError
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.requirements_extractor import ExtractionFailedError
from llm_resume_screening.text.extraction import (
    ExtractionError,
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
)

HTTP_STATUS: Final[Mapping[ErrorCode, HTTPStatus]] = {
    ErrorCode.SESSION_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.REQUIREMENT_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.RESUME_NOT_FOUND: HTTPStatus.NOT_FOUND,
    ErrorCode.VACANCY_EXISTS: HTTPStatus.CONFLICT,
    ErrorCode.NO_VACANCY: HTTPStatus.CONFLICT,
    ErrorCode.REQUIREMENTS_LOCKED: HTTPStatus.CONFLICT,
    ErrorCode.REQUIREMENTS_APPROVED: HTTPStatus.CONFLICT,
    ErrorCode.REQUIREMENTS_NOT_APPROVED: HTTPStatus.CONFLICT,
    ErrorCode.NO_INCLUDED_REQUIREMENTS: HTTPStatus.CONFLICT,
    ErrorCode.RESUME_PROCESSING: HTTPStatus.CONFLICT,
    ErrorCode.INVALID_STATE: HTTPStatus.CONFLICT,
    ErrorCode.CATEGORY_FULL: HTTPStatus.CONFLICT,
    ErrorCode.RESUME_LIMIT_REACHED: HTTPStatus.CONFLICT,
    ErrorCode.FILE_TOO_LARGE: HTTPStatus.CONTENT_TOO_LARGE,
    ErrorCode.UNSUPPORTED_FORMAT: HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
    ErrorCode.UNREADABLE_FILE: HTTPStatus.UNPROCESSABLE_CONTENT,
    ErrorCode.TEXT_TOO_SHORT: HTTPStatus.UNPROCESSABLE_CONTENT,
    ErrorCode.TEXT_TOO_LONG: HTTPStatus.UNPROCESSABLE_CONTENT,
    ErrorCode.INVALID_REQUIREMENT: HTTPStatus.UNPROCESSABLE_CONTENT,
    ErrorCode.LLM_FAILED: HTTPStatus.BAD_GATEWAY,
    ErrorCode.LLM_RATE_LIMITED: HTTPStatus.SERVICE_UNAVAILABLE,
}


async def app_error_handler(_request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=HTTP_STATUS[error.code],
        content={"detail": {"code": error.code, "message": error.message}},
        headers=dict(error.headers) if error.headers else None,
    )


LLM_ERROR_TYPES = (ExtractionFailedError, LlmProviderError, LlmRateLimitError)


def llm_error_to_app_error(error: Exception) -> AppError:
    if isinstance(error, LlmRateLimitError):
        headers = None
        if error.retry_after_seconds is not None:
            headers = {"Retry-After": str(max(1, math.ceil(error.retry_after_seconds)))}
        return AppError(ErrorCode.LLM_RATE_LIMITED, str(error), headers)
    return AppError(ErrorCode.LLM_FAILED, str(error))


async def llm_error_handler(request: Request, error: Exception) -> JSONResponse:
    return await app_error_handler(request, llm_error_to_app_error(error))


EXTRACTION_ERROR_TYPES = (FileTooLargeError, UnsupportedFormatError, UnreadableFileError)


async def extraction_error_handler(request: Request, error: ExtractionError) -> JSONResponse:
    return await app_error_handler(request, AppError(ErrorCode(error.code), str(error)))
