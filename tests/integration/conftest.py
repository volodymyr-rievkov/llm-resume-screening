from collections.abc import Iterator
from pathlib import Path

import pytest

from llm_resume_screening.config import Settings, get_settings
from tests.shared.factories.settings import SettingsFactory

SETTINGS_ENV_VARS = tuple(name.upper() for name in Settings.model_fields)


@pytest.fixture
def env_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Empty cwd without relied-on settings env vars and with a clean `get_settings` cache."""
    monkeypatch.chdir(tmp_path)
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def env_example_path() -> Path:
    return Path(__file__).resolve().parents[2] / ".env.example"


@pytest.fixture
def settings() -> Settings:
    """Explicit limits so boundary tests do not depend on defaults."""
    return SettingsFactory.build(
        max_requirement_chars=100,
        max_quote_chars=150,
        max_explanation_chars=200,
        length_tolerance_percent=5,
        extraction_llm_validation_retries=2,
        extraction_llm_rate_limit_max_waits=2,
        extraction_llm_rate_limit_default_wait_seconds=30,
        extraction_llm_rate_limit_max_wait_seconds=30,
        evaluation_llm_validation_retries=2,
        evaluation_llm_rate_limit_max_waits=2,
        evaluation_llm_rate_limit_default_wait_seconds=30,
        evaluation_llm_rate_limit_max_wait_seconds=30,
    )
