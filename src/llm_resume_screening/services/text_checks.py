"""Shared text length checks; see specs/resume-screening-prototype/SPEC.md section 6."""

from llm_resume_screening.config import Settings
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.text.cleaning import count_meaningful_chars


def check_min_length(text: str, settings: Settings, subject: str) -> None:
    if count_meaningful_chars(text) < settings.min_text_chars:
        raise AppError(ErrorCode.TEXT_TOO_SHORT, f"The {subject} text is empty or too short (scanned file?).")


def check_max_length(text: str, settings: Settings, subject: str) -> None:
    if len(text) > settings.max_text_chars:
        raise AppError(ErrorCode.TEXT_TOO_LONG, f"The {subject} text exceeds {settings.max_text_chars} characters.")


def check_length(text: str, settings: Settings, subject: str) -> None:
    check_min_length(text, settings, subject)
    check_max_length(text, settings, subject)
