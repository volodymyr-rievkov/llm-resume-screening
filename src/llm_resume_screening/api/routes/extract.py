"""POST /extract; see specs/resume-screening-prototype/SPEC.md section 10."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile

from llm_resume_screening.api.dependencies import get_app_settings
from llm_resume_screening.api.errors import AppError
from llm_resume_screening.api.schemas import ExtractOut
from llm_resume_screening.config import Settings
from llm_resume_screening.services.text_checks import check_min_length
from llm_resume_screening.text.cleaning import clean_text
from llm_resume_screening.text.extraction import (
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
    extract_text,
)

router = APIRouter()

STATUS_BY_CODE = {"file_too_large": 413, "unsupported_format": 415, "unreadable_file": 422}


@router.post("/extract")
async def extract(file: UploadFile, settings: Annotated[Settings, Depends(get_app_settings)]) -> ExtractOut:
    data = await file.read(settings.max_file_bytes + 1)
    try:
        raw = await asyncio.to_thread(extract_text, file.filename or "", data, settings.max_file_bytes)
    except (FileTooLargeError, UnsupportedFormatError, UnreadableFileError) as error:
        raise AppError(STATUS_BY_CODE[error.code], error.code, str(error)) from error
    text = clean_text(raw)
    check_min_length(text, settings, "file")
    return ExtractOut(text=text, char_count=len(text), max_chars=settings.max_text_chars)
