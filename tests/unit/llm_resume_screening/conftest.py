import pytest

from llm_resume_screening.config import get_settings


@pytest.fixture
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
