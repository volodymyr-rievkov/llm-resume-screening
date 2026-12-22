from collections.abc import Iterator
from pathlib import Path

import pytest

from llm_resume_screening.config import Settings, get_settings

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
