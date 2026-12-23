from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.config import Settings, get_settings
from tests.shared.factories.settings import SettingsFactory
from tests.unit.mocks import make_repository


@pytest.fixture
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def repo(mocker: MockerFixture) -> Any:
    return make_repository(mocker)


@pytest.fixture
def settings() -> Settings:
    return SettingsFactory.build()
