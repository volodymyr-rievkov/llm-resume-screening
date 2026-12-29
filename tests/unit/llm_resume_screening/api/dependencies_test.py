from collections.abc import Callable
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from llm_resume_screening.api import dependencies
from llm_resume_screening.api.errors import HTTP_STATUS
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Session
from llm_resume_screening.services.errors import DEFAULT_MESSAGES, AppError, ErrorCode
from tests.shared.factories.domain import FIXED_TIME, SessionFactory
from tests.shared.factories.settings import SettingsFactory

TTL = timedelta(hours=1)


@pytest.fixture
def ttl_settings():
    return SettingsFactory.build(session_ttl_hours=1)


def _clock(offset: timedelta) -> Callable[[], datetime]:
    return lambda: FIXED_TIME + offset


async def _active(repo: Any, settings: Settings, offset: timedelta = timedelta(0)) -> Session:
    return await dependencies.get_active_session("sid", repo, settings, _clock(offset))


async def test_missing_session_is_not_found(repo, ttl_settings):
    repo.get_session.return_value = None

    with pytest.raises(AppError) as info:
        await _active(repo, ttl_settings)

    assert (HTTP_STATUS[info.value.code], info.value.code) == (404, "session_not_found")
    assert info.value.message == DEFAULT_MESSAGES[ErrorCode.SESSION_NOT_FOUND]
    repo.get_session.assert_awaited_once_with("sid")
    repo.touch_session.assert_not_awaited()


async def test_expired_session_is_deleted_and_not_found(repo, ttl_settings):
    session = SessionFactory.build(last_activity_at=FIXED_TIME)
    repo.get_session.return_value = session

    with pytest.raises(AppError) as info:
        await _active(repo, ttl_settings, TTL + timedelta(seconds=1))

    assert (HTTP_STATUS[info.value.code], info.value.code) == (404, "session_not_found")
    repo.delete_session.assert_awaited_once_with("sid")
    repo.touch_session.assert_not_awaited()


@pytest.mark.parametrize("offset", [timedelta(0), TTL])
async def test_active_session_is_touched_and_returned(repo, ttl_settings, offset):
    session = SessionFactory.build(last_activity_at=FIXED_TIME)
    repo.get_session.return_value = session

    assert await _active(repo, ttl_settings, offset) is session

    repo.touch_session.assert_awaited_once_with("sid")
    repo.delete_session.assert_not_awaited()


@pytest.mark.parametrize(
    ("accessor", "attribute"),
    [
        (dependencies.get_repository, "repository"),
        (dependencies.get_runner, "runner"),
        (dependencies.get_session_locks, "session_locks"),
        (dependencies.get_extraction_registry, "extraction_registry"),
        (dependencies.get_app_settings, "settings"),
        (dependencies.get_clock, "clock"),
        (dependencies.get_extraction_client, "extraction_client"),
    ],
)
def test_accessors_read_app_state(accessor, attribute):
    sentinel = object()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(**{attribute: sentinel})))

    assert accessor(request) is sentinel
