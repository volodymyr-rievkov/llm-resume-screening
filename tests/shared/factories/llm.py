from polyfactory.factories import DataclassFactory
from polyfactory.factories.pydantic_factory import ModelFactory

from llm_resume_screening.config import LlmProfile
from llm_resume_screening.llm.client import LlmRequest


class LlmRequestFactory(DataclassFactory[LlmRequest]):
    __model__ = LlmRequest


class LlmProfileFactory(ModelFactory[LlmProfile]):
    """Profile equal to the default extraction profile (SPEC 3.1)."""

    __model__ = LlmProfile

    base_url = "https://api.groq.com/openai/v1"
    api_key = "test-key"
    model = "openai/gpt-oss-120b"
    reasoning_effort = "low"
    max_output_tokens = 4096
    timeout_seconds = 120
    validation_retries = 2
    rate_limit_max_waits = 3
    rate_limit_default_wait_seconds = 10
    rate_limit_max_wait_seconds = 10
