"""POST /files/text; see specs/resume-screening-prototype/SPEC.md section 10."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile

from llm_resume_screening.api.dependencies import get_app_settings
from llm_resume_screening.api.schemas import FileTextOut
from llm_resume_screening.config import Settings
from llm_resume_screening.services.text_checks import check_min_length
from llm_resume_screening.text.cleaning import clean_text
from llm_resume_screening.text.extraction import extract_text

router = APIRouter(prefix="/files")


def _clean_file_text(filename: str, data: bytes, max_bytes: int) -> str:
    return clean_text(extract_text(filename, data, max_bytes))


@router.post("/text")
async def read_file_text(file: UploadFile, settings: Annotated[Settings, Depends(get_app_settings)]) -> FileTextOut:
    data = await file.read(settings.max_file_bytes + 1)
    text = await asyncio.to_thread(_clean_file_text, file.filename or "", data, settings.max_file_bytes)
    check_min_length(text, settings, "file")
    return FileTextOut(text=text, char_count=len(text), max_chars=settings.max_text_chars)
