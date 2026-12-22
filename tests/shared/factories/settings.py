from polyfactory.factories.pydantic_factory import ModelFactory

from llm_resume_screening.config import Settings


class SettingsFactory(ModelFactory[Settings]):
    """Valid settings with model defaults; never reads a real `.env`."""

    __model__ = Settings
    __use_defaults__ = True

    extraction_llm_api_key = "test-key"
    evaluation_llm_api_key = "test-key"
