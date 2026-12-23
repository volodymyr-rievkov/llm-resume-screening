from unittest.mock import MagicMock

import pytest

from llm_resume_screening.storage.repository import Repository
from tests.shared.factories.domain import FIXED_TIME
from tests.unit.mocks import make_connection


@pytest.fixture
def conn() -> MagicMock:
    return make_connection()


@pytest.fixture
def repository(conn: MagicMock) -> Repository:
    return Repository(conn, lambda: FIXED_TIME)
