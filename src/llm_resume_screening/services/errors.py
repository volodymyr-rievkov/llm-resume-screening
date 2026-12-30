"""Error codes and the application error; see docs/specs/resume-screening-prototype/SPEC.md section 10."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    SESSION_NOT_FOUND = "session_not_found"
    REQUIREMENT_NOT_FOUND = "requirement_not_found"
    RESUME_NOT_FOUND = "resume_not_found"
    VACANCY_EXISTS = "vacancy_exists"
    NO_VACANCY = "no_vacancy"
    REQUIREMENTS_EXIST = "requirements_exist"
    NO_INCLUDED_REQUIREMENTS = "no_included_requirements"
    RESUME_PROCESSING = "resume_processing"
    REQUIREMENTS_CHANGED = "requirements_changed"
    LAST_REQUIREMENT = "last_requirement"
    EXTRACTION_RUNNING = "extraction_running"
    RESUME_LIMIT_REACHED = "resume_limit_reached"
    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_FORMAT = "unsupported_format"
    UNREADABLE_FILE = "unreadable_file"
    TEXT_TOO_SHORT = "text_too_short"
    TEXT_TOO_LONG = "text_too_long"
    INVALID_REQUIREMENT = "invalid_requirement"
    LLM_FAILED = "llm_failed"
    LLM_RATE_LIMITED = "llm_rate_limited"


DEFAULT_MESSAGES: Final[Mapping[ErrorCode, str]] = {
    ErrorCode.SESSION_NOT_FOUND: "Session not found.",
    ErrorCode.REQUIREMENT_NOT_FOUND: "Requirement not found.",
    ErrorCode.RESUME_NOT_FOUND: "Resume not found.",
    ErrorCode.VACANCY_EXISTS: "The session already has a vacancy.",
    ErrorCode.NO_VACANCY: "The session has no vacancy.",
    ErrorCode.REQUIREMENTS_EXIST: "The session already has requirements; confirm re-extraction to replace them.",
    ErrorCode.NO_INCLUDED_REQUIREMENTS: "Include at least one requirement before evaluating.",
    ErrorCode.RESUME_PROCESSING: "The resume is being evaluated.",
    ErrorCode.REQUIREMENTS_CHANGED: "The requirements were changed elsewhere. Reload the page.",
    ErrorCode.LAST_REQUIREMENT: "At least one requirement is needed.",
    ErrorCode.EXTRACTION_RUNNING: "The requirements are already being extracted.",
}


class AppError(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None, headers: Mapping[str, str] | None = None) -> None:
        message = DEFAULT_MESSAGES[code] if message is None else message
        super().__init__(message)
        self.code = code
        self.message = message
        self.headers = headers
