"""Backend settings; fields and defaults are specified in specs/resume-screening-prototype/SPEC.md."""

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LlmProfile(BaseModel):
    """One task's LLM connection and limits; see SPEC section 3.1."""

    model_config = ConfigDict(frozen=True)

    base_url: str
    api_key: SecretStr
    model: str
    reasoning_effort: Literal["low", "medium", "high"]
    max_output_tokens: int
    timeout_seconds: float
    validation_retries: int
    rate_limit_max_waits: int
    rate_limit_default_wait_seconds: float
    rate_limit_max_wait_seconds: float


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    extraction_llm_base_url: str = "https://api.groq.com/openai/v1"
    extraction_llm_api_key: SecretStr
    extraction_llm_model: str = "openai/gpt-oss-120b"
    extraction_llm_reasoning_effort: Literal["low", "medium", "high"] = "low"
    extraction_llm_max_output_tokens: int = Field(4096, ge=256)
    extraction_llm_timeout_seconds: float = Field(120, gt=0)
    extraction_llm_validation_retries: int = Field(2, ge=0)
    extraction_llm_rate_limit_max_waits: int = Field(3, ge=0)
    extraction_llm_rate_limit_default_wait_seconds: float = Field(10, gt=0)
    extraction_llm_rate_limit_max_wait_seconds: float = Field(10, gt=0)
    evaluation_llm_base_url: str = "https://api.groq.com/openai/v1"
    evaluation_llm_api_key: SecretStr
    evaluation_llm_model: str = "openai/gpt-oss-120b"
    evaluation_llm_reasoning_effort: Literal["low", "medium", "high"] = "low"
    evaluation_llm_max_output_tokens: int = Field(8192, ge=256)
    evaluation_llm_timeout_seconds: float = Field(120, gt=0)
    evaluation_llm_validation_retries: int = Field(2, ge=0)
    evaluation_llm_rate_limit_max_waits: int = Field(3, ge=0)
    evaluation_llm_rate_limit_default_wait_seconds: float = Field(10, gt=0)
    evaluation_llm_rate_limit_max_wait_seconds: float = Field(10, gt=0)
    evaluation_llm_max_concurrency: int = Field(2, ge=1)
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

    def _llm_profile(self, prefix: str) -> LlmProfile:
        return LlmProfile(**{name: getattr(self, f"{prefix}_{name}") for name in LlmProfile.model_fields})

    @property
    def extraction_llm(self) -> LlmProfile:
        return self._llm_profile("extraction_llm")

    @property
    def evaluation_llm(self) -> LlmProfile:
        return self._llm_profile("evaluation_llm")


@cache
def get_settings() -> Settings:
    return Settings()
