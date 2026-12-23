from collections.abc import Awaitable
from typing import Any

import pytest

from llm_resume_screening.api.errors import AppError
from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, Requirement, RequirementSource, Session
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.services import requirements_service as service
from llm_resume_screening.services.requirements_extractor import ExtractedRequirement, ExtractionFailedError
from llm_resume_screening.storage.repository import NewRequirement
from tests.shared.factories.domain import RequirementFactory, SessionFactory
from tests.shared.factories.settings import SettingsFactory


def _session(**kwargs: Any) -> Session:
    kwargs.setdefault("vacancy_text", "vacancy")
    kwargs.setdefault("requirements_approved", False)
    return SessionFactory.build(**kwargs)


def _allowed(settings: Settings) -> int:
    return allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)


def _extracted(category: Category, text: str = "text", **kwargs: Any) -> ExtractedRequirement:
    kwargs.setdefault("quote", "q")
    kwargs.setdefault("quote_confirmed", True)
    return ExtractedRequirement(category=category, text=text, **kwargs)


async def _code(coro: Awaitable[Any]) -> tuple[int, str]:
    with pytest.raises(AppError) as info:
        await coro
    return info.value.status_code, info.value.code


# ---- run_extraction ----


async def test_run_extraction_requires_vacancy(repo, runner, mocker, settings):
    session = _session(vacancy_text=None, requirements_approved=True)

    assert await _code(service.run_extraction(repo, mocker.Mock(), runner, session, settings, replace=True)) == (
        409,
        "no_vacancy",
    )
    runner.cancel.assert_not_awaited()


async def test_run_extraction_approved_needs_replace(repo, runner, mocker, settings):
    extract = mocker.patch.object(service, "extract_requirements")
    session = _session(requirements_approved=True)

    assert await _code(service.run_extraction(repo, mocker.Mock(), runner, session, settings)) == (
        409,
        "requirements_approved",
    )
    extract.assert_not_awaited()
    runner.cancel.assert_not_awaited()
    repo.replace_requirements.assert_not_called()


@pytest.mark.parametrize(("approved", "replace"), [(True, True), (False, True), (False, False)])
async def test_run_extraction_cancels_runner_between_extract_and_replace(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, mocker, settings, approved, replace
):
    calls: list[str] = []

    def recorder(name: str, result: Any = None) -> Any:
        async def call(*_: Any) -> Any:
            calls.append(name)
            return result

        return call

    mocker.patch.object(service, "extract_requirements", side_effect=recorder("extract", []))
    runner.cancel.side_effect = recorder("cancel")
    repo.replace_requirements.side_effect = recorder("replace", [])
    session = _session(requirements_approved=approved)

    await service.run_extraction(repo, mocker.Mock(), runner, session, settings, replace=replace)

    assert calls == ["extract", "cancel", "replace"]
    runner.cancel.assert_awaited_once_with(session.id)


async def test_run_extraction_error_changes_nothing(repo, runner, mocker, settings):
    mocker.patch.object(service, "extract_requirements", side_effect=ExtractionFailedError("bad"))

    with pytest.raises(ExtractionFailedError):
        await service.run_extraction(
            repo, mocker.Mock(), runner, _session(requirements_approved=True), settings, replace=True
        )

    runner.cancel.assert_not_awaited()
    repo.replace_requirements.assert_not_called()


async def test_run_extraction_marks_overflow_not_included_per_category_in_order(repo, runner, mocker, settings):
    critical_limit = CATEGORY_LIMITS[Category.CRITICAL]
    items = [_extracted(Category.CRITICAL, f"c{i}") for i in range(critical_limit + 2)]
    items.insert(1, _extracted(Category.NICE_TO_HAVE, "n0"))
    extract = mocker.patch.object(service, "extract_requirements", return_value=items)
    stored = [RequirementFactory.build()]
    repo.replace_requirements.return_value = stored
    client, session, sleep = mocker.Mock(), _session(), mocker.Mock()

    result = await service.run_extraction(repo, client, runner, session, settings, sleep=sleep)

    assert result == stored
    extract.assert_awaited_once_with(client, session.vacancy_text, settings, sleep)
    session_id, new_items = repo.replace_requirements.await_args.args
    assert session_id == session.id
    assert [i.text for i in new_items] == [i.text for i in items]
    assert [i.included for i in new_items if i.category is Category.CRITICAL] == [True] * critical_limit + [False] * 2
    assert [i.included for i in new_items if i.category is Category.NICE_TO_HAVE] == [True]
    assert all(i.source is RequirementSource.LLM for i in new_items)


async def test_run_extraction_keeps_missing_quote_unconfirmed(repo, runner, mocker, settings):
    item = _extracted(Category.MUST_HAVE, quote=None, quote_confirmed=False)
    mocker.patch.object(service, "extract_requirements", return_value=[item])
    repo.replace_requirements.return_value = []

    await service.run_extraction(repo, mocker.Mock(), runner, _session(), settings)

    (new_item,) = repo.replace_requirements.await_args.args[1]
    assert (new_item.quote, new_item.quote_confirmed) == (None, False)
    assert isinstance(new_item, NewRequirement)


# ---- add_requirement ----


async def test_add_requirement_strips_text_and_stores_manual(repo, settings):
    session = _session()
    repo.list_requirements.return_value = []
    created = RequirementFactory.build()
    repo.add_requirement.return_value = created

    result = await service.add_requirement(repo, session, Category.CRITICAL, "  Python  ", settings)

    assert result == created
    repo.add_requirement.assert_awaited_once_with(
        session.id,
        NewRequirement(
            category=Category.CRITICAL,
            text="Python",
            quote=None,
            quote_confirmed=None,
            source=RequirementSource.MANUAL,
            included=True,
        ),
    )


@pytest.mark.parametrize("offset", [None, "plain", "tolerance"])
async def test_add_requirement_length_boundaries(repo, settings, offset):
    settings = SettingsFactory.build(max_requirement_chars=100, length_tolerance_percent=5)
    repo.list_requirements.return_value = []
    length = {None: 1, "plain": settings.max_requirement_chars + 1, "tolerance": _allowed(settings)}[offset]

    await service.add_requirement(repo, _session(), Category.MUST_HAVE, "x" * length, settings)

    repo.add_requirement.assert_awaited_once()


@pytest.mark.parametrize("text", ["", "   "])
async def test_add_requirement_empty_text_invalid(repo, settings, text):
    assert await _code(service.add_requirement(repo, _session(), Category.CRITICAL, text, settings)) == (
        422,
        "invalid_requirement",
    )


async def test_add_requirement_over_allowed_length_invalid(repo, settings):
    text = "x" * (_allowed(settings) + 1)

    assert await _code(service.add_requirement(repo, _session(), Category.CRITICAL, text, settings)) == (
        422,
        "invalid_requirement",
    )
    repo.add_requirement.assert_not_called()


async def test_add_requirement_category_full(repo, settings):
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.list_requirements.return_value = full

    assert await _code(service.add_requirement(repo, _session(), Category.CRITICAL, "t", settings)) == (
        409,
        "category_full",
    )


async def test_add_requirement_not_included_do_not_count_and_other_category_ignored(repo, settings):
    limit = CATEGORY_LIMITS[Category.CRITICAL]
    repo.list_requirements.return_value = [
        RequirementFactory.build(category=Category.CRITICAL, included=True) for _ in range(limit - 1)
    ] + [
        RequirementFactory.build(category=Category.CRITICAL, included=False),
        RequirementFactory.build(category=Category.MUST_HAVE, included=True),
    ]

    await service.add_requirement(repo, _session(), Category.CRITICAL, "t", settings)

    repo.add_requirement.assert_awaited_once()


async def test_add_requirement_locked(repo, settings):
    session = _session(requirements_approved=True)

    assert await _code(service.add_requirement(repo, session, Category.CRITICAL, "t", settings)) == (
        409,
        "requirements_locked",
    )


# ---- update_requirement ----


async def _update(repo: Any, settings: Settings, session: Session | None = None, **changes: Any) -> Requirement:
    args = {"text": None, "category": None, "included": None} | changes
    return await service.update_requirement(repo, session or _session(), 1, settings=settings, **args)


async def test_update_requirement_not_found(repo, settings):
    repo.get_requirement.return_value = None

    assert await _code(_update(repo, settings, text="x")) == (404, "requirement_not_found")


async def test_update_requirement_locked(repo, settings):
    session = _session(requirements_approved=True)

    assert await _code(_update(repo, settings, session, text="x")) == (409, "requirements_locked")


async def test_update_requirement_text_changes_only_text(repo, settings):
    current = RequirementFactory.build(
        category=Category.MUST_HAVE, included=True, source=RequirementSource.LLM, quote="q", quote_confirmed=True
    )
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, settings, text="  new  ")

    assert result == current.model_copy(update={"text": "new"})


@pytest.mark.parametrize("text", ["", "x" * 1000])
async def test_update_requirement_invalid_text(repo, settings, text):
    repo.get_requirement.return_value = RequirementFactory.build()

    assert await _code(_update(repo, settings, text=text)) == (422, "invalid_requirement")


@pytest.mark.parametrize(
    ("padding", "changes"),
    [
        pytest.param("", {"included": False}, id="exclude"),
        pytest.param("  ", {"included": False}, id="exclude_padded_text"),
        pytest.param("", {"category": Category.CRITICAL}, id="move"),
    ],
)
async def test_update_requirement_unchanged_over_long_text_is_not_checked(repo, settings, padding, changes):
    current = RequirementFactory.build(category=Category.MUST_HAVE, included=True, text="x" * (_allowed(settings) + 1))
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, settings, text=f"{padding}{current.text}{padding}", **changes)

    assert result == current.model_copy(update=changes)


async def test_update_requirement_changed_over_long_text_is_invalid(repo, settings):
    current = RequirementFactory.build(text="x" * (_allowed(settings) + 1))
    repo.get_requirement.return_value = current

    assert await _code(_update(repo, settings, text=f"{current.text}y", included=False)) == (
        422,
        "invalid_requirement",
    )
    repo.update_requirement.assert_not_called()


async def test_update_requirement_moving_into_full_category(repo, settings):
    current = RequirementFactory.build(category=Category.MUST_HAVE, included=True)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]

    assert await _code(_update(repo, settings, category=Category.CRITICAL)) == (409, "category_full")
    repo.update_requirement.assert_not_called()


async def test_update_requirement_including_into_full_category(repo, settings):
    current = RequirementFactory.build(category=Category.CRITICAL, included=False)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]

    assert await _code(_update(repo, settings, included=True)) == (409, "category_full")


async def test_update_requirement_excluding_is_always_allowed(repo, settings):
    current = RequirementFactory.build(category=Category.CRITICAL, included=True)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, settings, included=False)

    assert result.included is False


async def test_update_requirement_own_slot_not_counted(repo, settings):
    """A requirement in a full category can change its text: it does not count against itself."""
    current = RequirementFactory.build(category=Category.CRITICAL, included=True)
    others = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL] - 1)
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *others]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, settings, text="other", category=Category.CRITICAL, included=True)

    assert result.text == "other"


async def test_update_requirement_move_to_room_keeps_source_and_quote(repo, settings):
    current = RequirementFactory.build(
        category=Category.MUST_HAVE, included=True, source=RequirementSource.LLM, quote="q", quote_confirmed=False
    )
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, settings, category=Category.CRITICAL)

    assert result == current.model_copy(update={"category": Category.CRITICAL})


# ---- delete_requirement ----


async def test_delete_requirement_not_found(repo):
    repo.get_requirement.return_value = None

    assert await _code(service.delete_requirement(repo, _session(), 5)) == (404, "requirement_not_found")


async def test_delete_requirement_locked(repo):
    assert await _code(service.delete_requirement(repo, _session(requirements_approved=True), 5)) == (
        409,
        "requirements_locked",
    )


async def test_delete_requirement_deletes(repo):
    session = _session()
    repo.get_requirement.return_value = RequirementFactory.build()

    await service.delete_requirement(repo, session, 5)

    repo.delete_requirement.assert_awaited_once_with(session.id, 5)


# ---- approve_requirements ----


async def test_approve_requires_included(repo, settings):
    repo.list_requirements.return_value = [RequirementFactory.build(included=False)]

    assert await _code(service.approve_requirements(repo, _session(), settings)) == (
        409,
        "no_included_requirements",
    )
    repo.set_requirements_approved.assert_not_called()


async def test_approve_locked(repo, settings):
    assert await _code(service.approve_requirements(repo, _session(requirements_approved=True), settings)) == (
        409,
        "requirements_locked",
    )


async def test_approve_over_allowed_text_does_not_block(repo, settings):
    session = _session()
    long_text = "x" * (_allowed(settings) + 10)
    repo.list_requirements.return_value = [RequirementFactory.build(included=True, text=long_text)]

    await service.approve_requirements(repo, session, settings)

    repo.set_requirements_approved.assert_awaited_once_with(session.id, approved=True)
