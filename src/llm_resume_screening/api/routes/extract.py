"""POST /extract; see specs/resume-screening-prototype/SPEC.md section 10."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile

from llm_resume_screening.api.dependencies import get_app_settings
from llm_resume_screening.api.schemas import ExtractOut
from llm_resume_screening.config import Settings
from llm_resume_screening.services.text_checks import check_min_length
from llm_resume_screening.text.cleaning import clean_text
from llm_resume_screening.text.extraction import extract_text

router = APIRouter(prefix="/extract")


@router.post("")
async def extract(file: UploadFile, settings: Annotated[Settings, Depends(get_app_settings)]) -> ExtractOut:
    data = await file.read(settings.max_file_bytes + 1)
    raw = await asyncio.to_thread(extract_text, file.filename or "", data, settings.max_file_bytes)
    text = clean_text(raw)
    check_min_length(text, settings, "file")
    return ExtractOut(text=text, char_count=len(text), max_chars=settings.max_text_chars)
