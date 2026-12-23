from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from pathlib import Path

import pytest

from llm_resume_screening.config import Settings, get_settings
from llm_resume_screening.storage.database import connect
from llm_resume_screening.storage.repository import Repository
from tests.shared.factories.domain import FIXED_TIME
from tests.shared.factories.settings import SettingsFactory

SETTINGS_ENV_VARS = tuple(name.upper() for name in Settings.model_fields)


@pytest.fixture
def env_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Empty cwd without relied-on settings env vars and with a clean `get_settings` cache."""
    monkeypatch.chdir(tmp_path)
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def env_example_path() -> Path:
    return Path(__file__).resolve().parents[2] / ".env.example"


@pytest.fixture
def settings() -> Settings:
    """Explicit limits so boundary tests do not depend on defaults."""
    return SettingsFactory.build(
        max_requirement_chars=100,
        max_quote_chars=150,
        max_explanation_chars=200,
        length_tolerance_percent=5,
        extraction_llm_validation_retries=2,
        extraction_llm_max_retries=2,
        extraction_llm_retry_wait_seconds=30,
        evaluation_llm_validation_retries=2,
        evaluation_llm_max_retries=2,
        evaluation_llm_retry_wait_seconds=30,
    )


class Clock:
    """Settable `now` for the repository."""

    def __init__(self) -> None:
        self.current = FIXED_TIME

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def repository(tmp_path: Path, clock: Clock) -> AsyncIterator[Repository]:
    conn = await connect(tmp_path / "data" / "app.db")
    yield Repository(conn, clock)
    await conn.close()


@pytest.fixture
def api_settings(settings: Settings, tmp_path: Path) -> Settings:
    """Settings for a real app: database in `tmp_path`, one evaluation worker for a deterministic order."""
    return settings.model_copy(
        update={"database_path": tmp_path / "data" / "app.db", "evaluation_llm_max_concurrency": 1}
    )
