from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from llm_resume_screening.config import LlmProfile, Settings, get_settings
from tests.shared.factories.settings import SettingsFactory

PREFIXES = ("extraction", "evaluation")
PROFILE_FIELDS = (
    "base_url",
    "api_key",
    "model",
    "reasoning_effort",
    "max_output_tokens",
    "timeout_seconds",
    "validation_retries",
    "max_retries",
    "retry_wait_seconds",
)
DEFAULTS = {
    "extraction_llm_max_output_tokens": 4096,
    "evaluation_llm_max_output_tokens": 4096,
    "extraction_llm_reasoning_effort": "medium",
    "evaluation_llm_reasoning_effort": "low",
    "extraction_llm_max_retries": 2,
    "evaluation_llm_max_retries": 3,
    "extraction_llm_retry_wait_seconds": 5,
    "evaluation_llm_retry_wait_seconds": 30,
    "evaluation_llm_max_concurrency": 1,
    "max_file_bytes": 5242880,
    "max_text_chars": 10000,
    "min_text_chars": 50,
    "max_resumes_per_session": 10,
    "max_requirement_chars": 100,
    "max_quote_chars": 150,
    "max_explanation_chars": 200,
    "length_tolerance_percent": 5,
    "session_ttl_hours": 24,
    "database_path": Path("data/app.db"),
}


PROFILE_DEFAULTS = {
    "base_url": "https://api.groq.com/openai/v1",
    "model": "openai/gpt-oss-120b",
    "timeout_seconds": 15,
    "validation_retries": 2,
}


@pytest.fixture
def api_key_env(monkeypatch):
    monkeypatch.setenv("EXTRACTION_LLM_API_KEY", "secret")
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "secret")
    return monkeypatch


def test_defaults_match_spec(api_key_env):
    settings = Settings(_env_file=None)

    for name, expected in DEFAULTS.items():
        assert getattr(settings, name) == expected, name
    for prefix in PREFIXES:
        assert getattr(settings, f"{prefix}_llm_api_key") == SecretStr("secret")
        for field, expected in PROFILE_DEFAULTS.items():
            assert getattr(settings, f"{prefix}_llm_{field}") == expected, (prefix, field)


@pytest.mark.parametrize("missing", ["EXTRACTION_LLM_API_KEY", "EVALUATION_LLM_API_KEY"])
def test_missing_api_key_raises(api_key_env, missing):
    api_key_env.delenv(missing)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_old_unprefixed_env_var_is_ignored(api_key_env):
    api_key_env.setenv("LLM_MODEL", "old/model")

    assert Settings(_env_file=None).extraction_llm_model == PROFILE_DEFAULTS["model"]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("EVALUATION_LLM_MAX_CONCURRENCY", "0"),
        *[
            (f"{prefix}_LLM_{name}", value)
            for prefix in ("EXTRACTION", "EVALUATION")
            for name, value in [
                ("MAX_OUTPUT_TOKENS", "255"),
                ("TIMEOUT_SECONDS", "0"),
                ("VALIDATION_RETRIES", "-1"),
                ("MAX_RETRIES", "-1"),
                ("RETRY_WAIT_SECONDS", "0"),
                ("REASONING_EFFORT", "extreme"),
            ]
        ],
        ("MAX_TEXT_CHARS", "0"),
        ("MIN_TEXT_CHARS", "0"),
        ("MAX_QUOTE_CHARS", "9"),
        ("LENGTH_TOLERANCE_PERCENT", "-1"),
        ("LENGTH_TOLERANCE_PERCENT", "51"),
        ("SESSION_TTL_HOURS", "0"),
    ],
)
def test_invalid_values_rejected(api_key_env, name, value):
    api_key_env.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        *[
            (f"{prefix}_LLM_{name}", value)
            for prefix in ("EXTRACTION", "EVALUATION")
            for name, value in [
                ("MAX_OUTPUT_TOKENS", "256"),
                ("VALIDATION_RETRIES", "0"),
                ("MAX_RETRIES", "0"),
            ]
        ],
        ("MAX_QUOTE_CHARS", "10"),
        ("LENGTH_TOLERANCE_PERCENT", "0"),
        ("LENGTH_TOLERANCE_PERCENT", "50"),
    ],
)
def test_boundary_values_accepted(api_key_env, name, value):
    api_key_env.setenv(name, value)

    assert getattr(Settings(_env_file=None), name.lower()) == int(value)


@pytest.mark.parametrize("prefix", PREFIXES)
def test_retry_wait_boundary_accepted(api_key_env, prefix):
    api_key_env.setenv(f"{prefix.upper()}_LLM_RETRY_WAIT_SECONDS", "0.1")

    assert getattr(Settings(_env_file=None), f"{prefix}_llm_retry_wait_seconds") == 0.1


@pytest.mark.parametrize("prefix", PREFIXES)
def test_old_rate_limit_env_vars_are_ignored(api_key_env, prefix):
    api_key_env.setenv(f"{prefix.upper()}_LLM_RATE_LIMIT_MAX_WAITS", "9")

    settings = Settings(_env_file=None)

    assert not hasattr(settings, f"{prefix}_llm_rate_limit_max_waits")
    assert getattr(settings, f"{prefix}_llm_max_retries") == DEFAULTS[f"{prefix}_llm_max_retries"]


def test_settings_factory_builds_valid_settings():
    settings = SettingsFactory.build()

    assert settings.extraction_llm_api_key.get_secret_value() == "test-key"
    assert settings.evaluation_llm_api_key.get_secret_value() == "test-key"
    assert settings.max_quote_chars == DEFAULTS["max_quote_chars"]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_llm_profile_holds_its_own_prefix_values(prefix):
    other = "evaluation" if prefix == "extraction" else "extraction"
    values = {
        "base_url": "https://own.example/v1",
        "api_key": "own-key",
        "model": "own/model",
        "reasoning_effort": "high",
        "max_output_tokens": 1111,
        "timeout_seconds": 11.5,
        "validation_retries": 4,
        "max_retries": 6,
        "retry_wait_seconds": 7.5,
    }
    overrides: dict[str, Any] = {f"{prefix}_llm_{name}": value for name, value in values.items()}
    settings = SettingsFactory.build(**overrides)

    profile = getattr(settings, f"{prefix}_llm")

    assert isinstance(profile, LlmProfile)
    for name in PROFILE_FIELDS:
        assert getattr(profile, name) == getattr(settings, f"{prefix}_llm_{name}"), name
    assert profile.api_key.get_secret_value() == "own-key"
    assert profile.model == "own/model"
    assert getattr(settings, f"{other}_llm").model != "own/model"


def test_llm_profile_is_frozen():
    profile = SettingsFactory.build().extraction_llm

    with pytest.raises(ValidationError):
        profile.model = "other"  # type: ignore[misc]


def test_get_settings_is_cached(api_key_env, clear_settings_cache):
    assert get_settings() is get_settings()
