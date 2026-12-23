import pytest

from tests.shared.fake_llm import FakeLlmClient


@pytest.fixture
def client() -> FakeLlmClient:
    return FakeLlmClient([])
