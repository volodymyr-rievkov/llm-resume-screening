from pathlib import Path

import pytest
from pydantic import ValidationError

from llm_resume_screening.config import Settings, get_settings
from tests.shared.factories.settings import SettingsFactory

KEYS = ("EXTRACTION_LLM_API_KEY=file-key", "EVALUATION_LLM_API_KEY=file-key")


def _write_env(directory: Path, *lines: str) -> None:
    (directory / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_settings_reads_key_and_override_from_env_file(env_dir: Path) -> None:
    expected = SettingsFactory.build(extraction_llm_model="custom/model", evaluation_llm_api_key="eval-key")
    _write_env(
        env_dir,
        f"EXTRACTION_LLM_API_KEY={expected.extraction_llm_api_key.get_secret_value()}",
        f"EVALUATION_LLM_API_KEY={expected.evaluation_llm_api_key.get_secret_value()}",
        f"EXTRACTION_LLM_MODEL={expected.extraction_llm_model}",
    )
    settings = Settings()
    assert settings.extraction_llm_api_key.get_secret_value() == expected.extraction_llm_api_key.get_secret_value()
    assert settings.evaluation_llm_api_key.get_secret_value() == "eval-key"
    assert settings.extraction_llm_model == expected.extraction_llm_model
    assert settings.evaluation_llm_model == SettingsFactory.build().evaluation_llm_model


def test_env_var_wins_over_env_file(env_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_env(env_dir, *KEYS, "EXTRACTION_LLM_MODEL=file/model")
    monkeypatch.setenv("EXTRACTION_LLM_MODEL", "env/model")
    assert Settings().extraction_llm_model == "env/model"


def test_invalid_env_file_value_raises(env_dir: Path) -> None:
    _write_env(env_dir, *KEYS, "EVALUATION_LLM_MAX_CONCURRENCY=0")
    with pytest.raises(ValidationError):
        Settings()


def test_get_settings_reads_env_file_and_is_cached(env_dir: Path) -> None:
    _write_env(env_dir, *KEYS, "EXTRACTION_LLM_MODEL=file/model")
    first = get_settings()
    assert first.extraction_llm_model == "file/model"
    assert get_settings() is first
