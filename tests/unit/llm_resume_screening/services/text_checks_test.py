from collections.abc import Callable

import pytest

from llm_resume_screening.api.errors import AppError
from llm_resume_screening.config import Settings
from llm_resume_screening.services import text_checks
from tests.shared.factories.settings import SettingsFactory


@pytest.fixture
def small_settings():
    return SettingsFactory.build(min_text_chars=10, max_text_chars=50)


def _code(
    check: Callable[[str, Settings, str], None], text: str, settings: Settings, subject: str = "resume"
) -> tuple[int, str, str]:
    with pytest.raises(AppError) as info:
        check(text, settings, subject)
    return info.value.status_code, info.value.code, info.value.message


@pytest.mark.parametrize("subject", ["resume", "vacancy"])
def test_check_min_length_rejects_short_text_naming_the_subject(small_settings, subject):
    status, code, message = _code(text_checks.check_min_length, "a b", small_settings, subject)

    assert (status, code) == (422, "text_too_short")
    assert message == f"The {subject} text is empty or too short (scanned file?)."


def test_check_min_length_counts_meaningful_chars_at_the_boundary(small_settings):
    text_checks.check_min_length("x" * 10, small_settings, "resume")
    assert _code(text_checks.check_min_length, "x" * 9 + " " * 5, small_settings)[1] == "text_too_short"


@pytest.mark.parametrize("subject", ["resume", "vacancy"])
def test_check_max_length_rejects_long_text_naming_the_subject(small_settings, subject):
    status, code, message = _code(text_checks.check_max_length, "x" * 51, small_settings, subject)

    assert (status, code) == (422, "text_too_long")
    assert message == f"The {subject} text exceeds {small_settings.max_text_chars} characters."


def test_check_max_length_accepts_exact_limit(small_settings):
    text_checks.check_max_length("x" * 50, small_settings, "resume")


def test_check_length_applies_both_rules_short_first(small_settings):
    text_checks.check_length("x" * 20, small_settings, "vacancy")
    assert _code(text_checks.check_length, "x", small_settings)[1] == "text_too_short"
    assert _code(text_checks.check_length, "x" * 60, small_settings)[1] == "text_too_long"
