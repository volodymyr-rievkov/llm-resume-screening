"""Error codes and the application error; see specs/resume-screening-prototype/SPEC.md section 10."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    SESSION_NOT_FOUND = "session_not_found"
    REQUIREMENT_NOT_FOUND = "requirement_not_found"
    RESUME_NOT_FOUND = "resume_not_found"
    VACANCY_EXISTS = "vacancy_exists"
    NO_VACANCY = "no_vacancy"
    REQUIREMENTS_LOCKED = "requirements_locked"
    REQUIREMENTS_APPROVED = "requirements_approved"
    REQUIREMENTS_NOT_APPROVED = "requirements_not_approved"
    NO_INCLUDED_REQUIREMENTS = "no_included_requirements"
    RESUME_PROCESSING = "resume_processing"
    INVALID_STATE = "invalid_state"
    CATEGORY_FULL = "category_full"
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
    ErrorCode.REQUIREMENTS_LOCKED: "Requirements are approved and can no longer change.",
    ErrorCode.REQUIREMENTS_APPROVED: "Requirements are approved; confirm re-extraction to replace them.",
    ErrorCode.REQUIREMENTS_NOT_APPROVED: "Approve the requirements before evaluating.",
    ErrorCode.NO_INCLUDED_REQUIREMENTS: "Include at least one requirement before approving.",
    ErrorCode.RESUME_PROCESSING: "The resume is being evaluated.",
    ErrorCode.INVALID_STATE: "Only failed resumes can be retried.",
}


class AppError(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None, headers: Mapping[str, str] | None = None) -> None:
        message = DEFAULT_MESSAGES[code] if message is None else message
        super().__init__(message)
        self.code = code
        self.message = message
        self.headers = headers
