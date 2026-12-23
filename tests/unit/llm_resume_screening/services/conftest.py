from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.config import Settings
from tests.shared.factories.settings import SettingsFactory
from tests.shared.fake_llm import FakeLlmClient
from tests.unit.mocks import make_repository


@pytest.fixture
def repo(mocker: MockerFixture) -> Any:
    return make_repository(mocker)


@pytest.fixture
def settings() -> Settings:
    return SettingsFactory.build()


@pytest.fixture
def client() -> FakeLlmClient:
    return FakeLlmClient([])
