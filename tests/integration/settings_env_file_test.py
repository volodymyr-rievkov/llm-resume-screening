from pathlib import Path

import pytest
from pydantic import ValidationError

from llm_resume_screening.config import Settings, get_settings
from tests.shared.factories.settings import SettingsFactory


def _write_env(directory: Path, *lines: str) -> None:
    (directory / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_settings_reads_key_and_override_from_env_file(env_dir: Path) -> None:
    expected = SettingsFactory.build(llm_model="custom/model")
    _write_env(env_dir, f"LLM_API_KEY={expected.llm_api_key.get_secret_value()}", f"LLM_MODEL={expected.llm_model}")
    settings = Settings()
    assert settings.llm_api_key.get_secret_value() == expected.llm_api_key.get_secret_value()
    assert settings.llm_model == expected.llm_model


def test_env_var_wins_over_env_file(env_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_env(env_dir, "LLM_API_KEY=file-key", "LLM_MODEL=file/model")
    monkeypatch.setenv("LLM_MODEL", "env/model")
    assert Settings().llm_model == "env/model"


def test_invalid_env_file_value_raises(env_dir: Path) -> None:
    _write_env(env_dir, "LLM_API_KEY=file-key", "LLM_MAX_CONCURRENCY=0")
    with pytest.raises(ValidationError):
        Settings()


def test_get_settings_reads_env_file_and_is_cached(env_dir: Path) -> None:
    _write_env(env_dir, "LLM_API_KEY=file-key", "LLM_MODEL=file/model")
    first = get_settings()
    assert first.llm_model == "file/model"
    assert get_settings() is first
