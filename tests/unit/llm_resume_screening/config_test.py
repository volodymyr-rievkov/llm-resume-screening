from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from llm_resume_screening.config import Settings, get_settings
from tests.shared.factories.settings import SettingsFactory

DEFAULTS = {
    "llm_base_url": "https://api.groq.com/openai/v1",
    "llm_model": "openai/gpt-oss-120b",
    "llm_reasoning_effort": "low",
    "llm_max_output_tokens": 4096,
    "llm_timeout_seconds": 120,
    "llm_max_concurrency": 2,
    "llm_validation_retries": 2,
    "llm_rate_limit_max_waits": 5,
    "llm_rate_limit_default_wait_seconds": 30,
    "max_file_bytes": 5242880,
    "max_text_chars": 10000,
    "min_text_chars": 50,
    "max_resumes_per_session": 50,
    "max_requirement_chars": 100,
    "max_quote_chars": 150,
    "max_explanation_chars": 200,
    "session_ttl_hours": 24,
    "database_path": Path("data/app.db"),
}


@pytest.fixture
def api_key_env(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "secret")
    return monkeypatch


def test_defaults_match_spec(api_key_env):
    settings = Settings(_env_file=None)

    assert settings.llm_api_key == SecretStr("secret")
    for name, expected in DEFAULTS.items():
        assert getattr(settings, name) == expected, name


def test_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LLM_MAX_CONCURRENCY", "0"),
        ("LLM_VALIDATION_RETRIES", "-1"),
        ("MAX_TEXT_CHARS", "0"),
        ("MIN_TEXT_CHARS", "0"),
        ("MAX_QUOTE_CHARS", "9"),
        ("SESSION_TTL_HOURS", "0"),
        ("LLM_REASONING_EFFORT", "extreme"),
    ],
)
def test_invalid_values_rejected(api_key_env, name, value):
    api_key_env.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(("name", "value"), [("LLM_VALIDATION_RETRIES", "0"), ("MAX_QUOTE_CHARS", "10")])
def test_boundary_values_accepted(api_key_env, name, value):
    api_key_env.setenv(name, value)

    assert getattr(Settings(_env_file=None), name.lower()) == int(value)


def test_settings_factory_builds_valid_settings():
    settings = SettingsFactory.build()

    assert settings.llm_api_key.get_secret_value() == "test-key"
    assert settings.max_quote_chars == DEFAULTS["max_quote_chars"]


def test_get_settings_is_cached(api_key_env, clear_settings_cache):
    assert get_settings() is get_settings()


def test_env_example_keys_match_settings_fields():
    lines = Path(".env.example").read_text(encoding="utf-8").splitlines()
    keys = {line.split("=", 1)[0] for line in lines if line and not line.startswith("#")}

    assert keys == {name.upper() for name in Settings.model_fields}
