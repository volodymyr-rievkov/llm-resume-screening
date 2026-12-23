import pytest

from llm_resume_screening.config import Settings
from tests.shared.constants import MAX_FILE_BYTES, MAX_TEXT_CHARS, MIN_TEXT_CHARS
from tests.shared.factories.settings import SettingsFactory


@pytest.fixture
def settings() -> Settings:
    return SettingsFactory.build(
        max_file_bytes=MAX_FILE_BYTES, min_text_chars=MIN_TEXT_CHARS, max_text_chars=MAX_TEXT_CHARS
    )
