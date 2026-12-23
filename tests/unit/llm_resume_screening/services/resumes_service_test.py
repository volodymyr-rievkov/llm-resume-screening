import hashlib
from collections.abc import Awaitable
from typing import Any

import pytest

from llm_resume_screening.api.errors import AppError
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import ResumeStatus, Session
from llm_resume_screening.services import resumes_service as service
from llm_resume_screening.storage.repository import NewResume
from llm_resume_screening.text.cleaning import clean_text
from tests.shared.factories.domain import ResumeFactory, SessionFactory
from tests.shared.factories.settings import SettingsFactory


def _session(**kwargs: Any) -> Session:
    kwargs.setdefault("vacancy_text", "vacancy")
    return SessionFactory.build(**kwargs)


async def _code(coro: Awaitable[Any]) -> tuple[int, str]:
    with pytest.raises(AppError) as info:
        await coro
    return info.value.status_code, info.value.code


@pytest.fixture
def small_settings() -> Settings:
    return SettingsFactory.build(min_text_chars=10, max_text_chars=50, max_resumes_per_session=3)


@pytest.fixture
def free_repo(repo):
    repo.find_resume_by_hash.return_value = None
    repo.count_resumes.return_value = 0
    repo.add_resume.return_value = ResumeFactory.build()
    return repo


async def _add(repo: Any, settings: Settings, text: str, session: Session | None = None) -> service.AddResumeResult:
    return await service.add_resume(repo, session or _session(), "cv.pdf", text, settings)


async def test_add_resume_requires_vacancy(repo, small_settings):
    assert await _code(_add(repo, small_settings, "x" * 20, _session(vacancy_text=None))) == (409, "no_vacancy")


async def test_add_resume_stores_cleaned_text_with_hash(free_repo, small_settings):
    session = _session()
    created = ResumeFactory.build()
    free_repo.add_resume.return_value = created
    raw = "  Alpha\u200b   beta\r\ngamma delta  "
    cleaned = clean_text(raw)

    result = await service.add_resume(free_repo, session, "cv.pdf", raw, small_settings)

    assert (result.resume, result.duplicate) == (created, False)
    free_repo.add_resume.assert_awaited_once_with(
        session.id,
        NewResume(
            filename="cv.pdf",
            text=cleaned,
            text_hash=hashlib.sha256(cleaned.encode("utf-8")).hexdigest(),
            status=ResumeStatus.PENDING,
            error=None,
            model=None,
        ),
    )


@pytest.mark.parametrize(("length", "ok"), [(9, False), (10, True)])
async def test_add_resume_min_boundary(free_repo, small_settings, length, ok):
    coro = _add(free_repo, small_settings, "x" * length)

    if ok:
        await coro
        free_repo.add_resume.assert_awaited_once()
    else:
        assert await _code(coro) == (422, "text_too_short")


async def test_add_resume_whitespace_does_not_count_as_meaningful(free_repo, small_settings):
    text = "ab " * 4 + "\n" * 2 + "c"  # 9 meaningful chars, longer when whitespace is counted

    assert await _code(_add(free_repo, small_settings, text)) == (422, "text_too_short")


@pytest.mark.parametrize(("length", "ok"), [(50, True), (51, False)])
async def test_add_resume_max_boundary(free_repo, small_settings, length, ok):
    coro = _add(free_repo, small_settings, "x" * length)

    if ok:
        await coro
    else:
        assert await _code(coro) == (422, "text_too_long")


async def test_add_resume_duplicate_returns_existing(repo, small_settings):
    existing = ResumeFactory.build()
    repo.find_resume_by_hash.return_value = existing

    result = await _add(repo, small_settings, "x" * 20)

    assert (result.resume, result.duplicate) == (existing, True)
    repo.add_resume.assert_not_called()
    repo.count_resumes.assert_not_called()


@pytest.mark.parametrize(("count", "ok"), [(2, True), (3, False)])
async def test_add_resume_count_limit(free_repo, small_settings, count, ok):
    free_repo.count_resumes.return_value = count
    coro = _add(free_repo, small_settings, "x" * 20)

    if ok:
        await coro
    else:
        assert await _code(coro) == (409, "resume_limit_reached")
        free_repo.add_resume.assert_not_called()


async def test_add_resume_check_order(repo, small_settings):
    """Short wins over long wins over duplicate wins over the count limit."""
    repo.find_resume_by_hash.return_value = ResumeFactory.build()
    repo.count_resumes.return_value = 99

    assert await _code(_add(repo, small_settings, "x")) == (422, "text_too_short")
    assert await _code(_add(repo, small_settings, "x" * 100)) == (422, "text_too_long")
    assert (await _add(repo, small_settings, "x" * 20)).duplicate is True
    repo.find_resume_by_hash.return_value = None
    assert await _code(_add(repo, small_settings, "x" * 20)) == (409, "resume_limit_reached")


# ---- delete_resume ----


async def test_delete_resume_not_found(repo):
    repo.get_resume.return_value = None

    assert await _code(service.delete_resume(repo, _session(), 1)) == (404, "resume_not_found")


async def test_delete_resume_processing(repo):
    repo.get_resume.return_value = ResumeFactory.build(status=ResumeStatus.PROCESSING)

    assert await _code(service.delete_resume(repo, _session(), 1)) == (409, "resume_processing")
    repo.delete_resume.assert_not_called()


@pytest.mark.parametrize("status", [ResumeStatus.PENDING, ResumeStatus.DONE, ResumeStatus.FAILED])
async def test_delete_resume_deletes(repo, status):
    session = _session()
    repo.get_resume.return_value = ResumeFactory.build(status=status)
    repo.delete_resume.return_value = True

    await service.delete_resume(repo, session, 7)

    repo.delete_resume.assert_awaited_once_with(session.id, 7)


async def test_delete_resume_claimed_after_the_check_is_processing(repo):
    session = _session()
    repo.get_resume.return_value = ResumeFactory.build(status=ResumeStatus.PENDING)
    repo.delete_resume.return_value = False

    assert await _code(service.delete_resume(repo, session, 7)) == (409, "resume_processing")
    repo.delete_resume.assert_awaited_once_with(session.id, 7)


# ---- retry_resume ----


async def test_retry_resume_not_found(repo):
    repo.get_resume.return_value = None

    assert await _code(service.retry_resume(repo, _session(), 1)) == (404, "resume_not_found")


@pytest.mark.parametrize("status", [ResumeStatus.PENDING, ResumeStatus.PROCESSING, ResumeStatus.DONE])
async def test_retry_resume_only_from_failed(repo, status):
    repo.get_resume.return_value = ResumeFactory.build(status=status)

    assert await _code(service.retry_resume(repo, _session(), 1)) == (409, "invalid_state")
    repo.set_resume_status.assert_not_called()


async def test_retry_resume_sets_pending_and_clears_error(repo):
    failed = ResumeFactory.build(status=ResumeStatus.FAILED, error="boom")
    repo.get_resume.return_value = failed

    result = await service.retry_resume(repo, _session(), failed.id)

    repo.set_resume_status.assert_awaited_once_with(failed.id, ResumeStatus.PENDING, None)
    assert (result.status, result.error) == (ResumeStatus.PENDING, None)
