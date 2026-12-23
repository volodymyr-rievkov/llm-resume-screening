import ast
from pathlib import Path

import pytest

from llm_resume_screening.services import errors
from llm_resume_screening.services.errors import DEFAULT_MESSAGES, AppError, ErrorCode

WIRE_CODES = [
    "session_not_found",
    "requirement_not_found",
    "resume_not_found",
    "vacancy_exists",
    "no_vacancy",
    "requirements_locked",
    "requirements_approved",
    "requirements_not_approved",
    "no_included_requirements",
    "resume_processing",
    "invalid_state",
    "category_full",
    "resume_limit_reached",
    "file_too_large",
    "unsupported_format",
    "unreadable_file",
    "text_too_short",
    "text_too_long",
    "invalid_requirement",
    "llm_failed",
    "llm_rate_limited",
]
FIXED_MESSAGES = {
    "session_not_found": "Session not found.",
    "requirement_not_found": "Requirement not found.",
    "resume_not_found": "Resume not found.",
    "vacancy_exists": "The session already has a vacancy.",
    "no_vacancy": "The session has no vacancy.",
    "requirements_locked": "Requirements are approved and can no longer change.",
    "requirements_approved": "Requirements are approved; confirm re-extraction to replace them.",
    "requirements_not_approved": "Approve the requirements before evaluating.",
    "no_included_requirements": "Include at least one requirement before approving.",
    "resume_processing": "The resume is being evaluated.",
    "invalid_state": "Only failed resumes can be retried.",
}


def test_codes_are_the_wire_codes():
    assert sorted(ErrorCode) == sorted(WIRE_CODES)
    assert [code.name for code in ErrorCode] == [code.value.upper() for code in ErrorCode]


def test_default_messages_are_the_fixed_texts():
    assert dict(DEFAULT_MESSAGES) == FIXED_MESSAGES


@pytest.mark.parametrize("code", list(DEFAULT_MESSAGES))
def test_app_error_takes_the_default_message(code):
    error = AppError(code)

    assert (error.code, error.message, error.headers, str(error)) == (
        code,
        DEFAULT_MESSAGES[code],
        None,
        DEFAULT_MESSAGES[code],
    )


@pytest.mark.parametrize("code", [ErrorCode.NO_VACANCY, ErrorCode.CATEGORY_FULL])
def test_explicit_message_and_headers_are_kept(code):
    headers = {"Retry-After": "7"}

    error = AppError(code, "other", headers)

    assert (error.message, error.headers, str(error)) == ("other", headers, "other")


def test_module_does_not_import_the_web_layer():
    tree = ast.parse(Path(errors.__file__).read_text(encoding="utf-8"))
    imported = [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    imported += [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]

    forbidden = ("fastapi", "starlette", "http", "llm_resume_screening.api")
    assert not [name for name in imported if name.startswith(forbidden)]
