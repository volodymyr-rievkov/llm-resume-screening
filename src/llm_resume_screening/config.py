"""Backend settings; fields and defaults are specified in specs/resume-screening-prototype/SPEC.md."""

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: SecretStr
    llm_model: str = "openai/gpt-oss-120b"
    llm_reasoning_effort: Literal["low", "medium", "high"] = "low"
    llm_max_output_tokens: int = Field(4096, ge=256)
    llm_timeout_seconds: float = Field(120, gt=0)
    llm_max_concurrency: int = Field(2, ge=1)
    llm_validation_retries: int = Field(2, ge=0)
    llm_rate_limit_max_waits: int = Field(5, ge=0)
    llm_rate_limit_default_wait_seconds: float = Field(30, gt=0)
    max_file_bytes: int = Field(5242880, gt=0)
    max_text_chars: int = Field(10000, gt=0)
    min_text_chars: int = Field(50, ge=1)
    max_resumes_per_session: int = Field(50, ge=1)
    max_requirement_chars: int = Field(100, ge=10)
    max_quote_chars: int = Field(150, ge=10)
    max_explanation_chars: int = Field(200, ge=10)
    length_tolerance_percent: int = Field(5, ge=0, le=50)
    session_ttl_hours: float = Field(24, gt=0)
    database_path: Path = Path("data/app.db")


@cache
def get_settings() -> Settings:
    return Settings()
