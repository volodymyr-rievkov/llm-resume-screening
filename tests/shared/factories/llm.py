from polyfactory.factories import DataclassFactory

from llm_resume_screening.llm.client import LlmRequest


class LlmRequestFactory(DataclassFactory[LlmRequest]):
    __model__ = LlmRequest
