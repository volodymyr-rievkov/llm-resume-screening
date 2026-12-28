from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from llm_resume_screening.config import Settings
from llm_resume_screening.domain.models import Category, Requirement, RequirementSource, Session
from llm_resume_screening.domain.rules import CATEGORY_LIMITS, allowed_chars
from llm_resume_screening.services import requirements_service as service
from llm_resume_screening.services.errors import AppError, ErrorCode
from llm_resume_screening.services.requirements_extractor import ExtractedRequirement, ExtractionFailedError
from llm_resume_screening.storage.repository import NewRequirement
from tests.shared.factories.domain import RequirementFactory, SessionFactory
from tests.shared.factories.settings import SettingsFactory


def _session(**kwargs: Any) -> Session:
    kwargs.setdefault("vacancy_text", "vacancy")
    return SessionFactory.build(**kwargs)


def _allowed(settings: Settings) -> int:
    return allowed_chars(settings.max_requirement_chars, settings.length_tolerance_percent)


def _extracted(category: Category, text: str = "text", **kwargs: Any) -> ExtractedRequirement:
    kwargs.setdefault("quote", "q")
    kwargs.setdefault("quote_confirmed", True)
    return ExtractedRequirement(category=category, text=text, **kwargs)


def _recorder(calls: list[str], name: str, result: Any = None) -> Any:
    async def call(*_: Any) -> Any:
        calls.append(name)
        return result

    return call


async def _code(coro: Awaitable[Any]) -> ErrorCode:
    with pytest.raises(AppError) as info:
        await coro
    return info.value.code


# ---- run_extraction ----


async def test_run_extraction_requires_vacancy(repo, runner, mocker, settings):
    repo.list_requirements.return_value = [RequirementFactory.build()]

    assert (
        await _code(service.run_extraction(repo, mocker.Mock(), runner, _session(vacancy_text=None), settings))
        == ErrorCode.NO_VACANCY
    )
    runner.cancel.assert_not_awaited()


@pytest.mark.parametrize(
    "stored",
    [
        pytest.param({"source": RequirementSource.LLM, "included": True}, id="extracted"),
        pytest.param({"source": RequirementSource.MANUAL, "included": True}, id="manual"),
        pytest.param({"source": RequirementSource.LLM, "included": False}, id="excluded"),
    ],
)
async def test_run_extraction_with_requirements_needs_replace(repo, runner, mocker, settings, stored):
    extract = mocker.patch.object(service, "extract_requirements")
    repo.list_requirements.return_value = [RequirementFactory.build(**stored)]
    session = _session()

    assert (
        await _code(service.run_extraction(repo, mocker.Mock(), runner, session, settings))
        == ErrorCode.REQUIREMENTS_EXIST
    )
    repo.list_requirements.assert_awaited_once_with(session.id)
    extract.assert_not_awaited()
    runner.cancel.assert_not_awaited()
    repo.replace_requirements.assert_not_called()


@pytest.mark.parametrize(("count", "replace"), [(2, True), (0, True), (0, False)])
async def test_run_extraction_cancels_runner_between_extract_and_replace(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, mocker, settings, count, replace
):
    calls: list[str] = []
    repo.list_requirements.return_value = RequirementFactory.batch(count)
    mocker.patch.object(service, "extract_requirements", side_effect=_recorder(calls, "extract", []))
    runner.cancel.side_effect = _recorder(calls, "cancel")
    repo.replace_requirements.side_effect = _recorder(calls, "replace", [])
    session = _session()

    await service.run_extraction(repo, mocker.Mock(), runner, session, settings, replace=replace)

    assert calls == ["extract", "cancel", "replace"]
    runner.cancel.assert_awaited_once_with(session.id)


async def test_run_extraction_error_changes_nothing(repo, runner, mocker, settings):
    mocker.patch.object(service, "extract_requirements", side_effect=ExtractionFailedError("bad"))

    with pytest.raises(ExtractionFailedError):
        await service.run_extraction(repo, mocker.Mock(), runner, _session(), settings, replace=True)

    runner.cancel.assert_not_awaited()
    repo.replace_requirements.assert_not_called()


async def test_run_extraction_marks_overflow_not_included_per_category_in_order(repo, runner, mocker, settings):
    critical_limit = CATEGORY_LIMITS[Category.CRITICAL]
    items = [_extracted(Category.CRITICAL, f"c{i}") for i in range(critical_limit + 2)]
    items.insert(1, _extracted(Category.NICE_TO_HAVE, "n0"))
    extract = mocker.patch.object(service, "extract_requirements", return_value=items)
    stored = [RequirementFactory.build()]
    repo.replace_requirements.return_value = stored
    repo.list_requirements.return_value = []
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
    repo.list_requirements.return_value = []

    await service.run_extraction(repo, mocker.Mock(), runner, _session(), settings)

    (new_item,) = repo.replace_requirements.await_args.args[1]
    assert (new_item.quote, new_item.quote_confirmed) == (None, False)
    assert isinstance(new_item, NewRequirement)


# ---- add_requirement ----


async def test_add_requirement_strips_text_and_stores_manual(repo, runner, settings):
    session = _session()
    repo.list_requirements.return_value = []
    created = RequirementFactory.build()
    repo.add_requirement.return_value = created

    result = await service.add_requirement(repo, runner, session, Category.CRITICAL, "  Python  ", settings)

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
async def test_add_requirement_length_boundaries(repo, runner, settings, offset):
    settings = SettingsFactory.build(max_requirement_chars=100, length_tolerance_percent=5)
    repo.list_requirements.return_value = []
    length = {None: 1, "plain": settings.max_requirement_chars + 1, "tolerance": _allowed(settings)}[offset]

    await service.add_requirement(repo, runner, _session(), Category.MUST_HAVE, "x" * length, settings)

    repo.add_requirement.assert_awaited_once()


@pytest.mark.parametrize("text", ["", "   "])
async def test_add_requirement_empty_text_invalid(repo, runner, settings, text):
    assert (
        await _code(service.add_requirement(repo, runner, _session(), Category.CRITICAL, text, settings))
        == ErrorCode.INVALID_REQUIREMENT
    )


async def test_add_requirement_over_allowed_length_invalid(repo, runner, settings):
    text = "x" * (_allowed(settings) + 1)

    assert (
        await _code(service.add_requirement(repo, runner, _session(), Category.CRITICAL, text, settings))
        == ErrorCode.INVALID_REQUIREMENT
    )
    repo.add_requirement.assert_not_called()


async def test_add_requirement_category_full(repo, runner, settings):
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.list_requirements.return_value = full

    assert (
        await _code(service.add_requirement(repo, runner, _session(), Category.CRITICAL, "t", settings))
        == ErrorCode.CATEGORY_FULL
    )


async def test_add_requirement_not_included_do_not_count_and_other_category_ignored(repo, runner, settings):
    limit = CATEGORY_LIMITS[Category.CRITICAL]
    repo.list_requirements.return_value = [
        RequirementFactory.build(category=Category.CRITICAL, included=True) for _ in range(limit - 1)
    ] + [
        RequirementFactory.build(category=Category.CRITICAL, included=False),
        RequirementFactory.build(category=Category.MUST_HAVE, included=True),
    ]

    await service.add_requirement(repo, runner, _session(), Category.CRITICAL, "t", settings)

    repo.add_requirement.assert_awaited_once()


# ---- update_requirement ----


async def _update(
    repo: Any, runner: Any, settings: Settings, session: Session | None = None, **changes: Any
) -> Requirement:
    args = {"text": None, "category": None, "included": None} | changes
    return await service.update_requirement(repo, runner, session or _session(), 1, settings=settings, **args)


async def test_update_requirement_not_found(repo, runner, settings):
    repo.get_requirement.return_value = None

    assert await _code(_update(repo, runner, settings, text="x")) == ErrorCode.REQUIREMENT_NOT_FOUND


async def test_update_requirement_text_changes_only_text(repo, runner, settings):
    current = RequirementFactory.build(
        category=Category.MUST_HAVE, included=True, source=RequirementSource.LLM, quote="q", quote_confirmed=True
    )
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, runner, settings, text="  new  ")

    assert result == current.model_copy(update={"text": "new"})


@pytest.mark.parametrize("text", ["", "x" * 1000])
async def test_update_requirement_invalid_text(repo, runner, settings, text):
    repo.get_requirement.return_value = RequirementFactory.build()

    assert await _code(_update(repo, runner, settings, text=text)) == ErrorCode.INVALID_REQUIREMENT


@pytest.mark.parametrize(
    ("padding", "changes"),
    [
        pytest.param("", {"included": False}, id="exclude"),
        pytest.param("  ", {"included": False}, id="exclude_padded_text"),
        pytest.param("", {"category": Category.CRITICAL}, id="move"),
    ],
)
async def test_update_requirement_unchanged_over_long_text_is_not_checked(repo, runner, settings, padding, changes):
    current = RequirementFactory.build(category=Category.MUST_HAVE, included=True, text="x" * (_allowed(settings) + 1))
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, runner, settings, text=f"{padding}{current.text}{padding}", **changes)

    assert result == current.model_copy(update=changes)


async def test_update_requirement_changed_over_long_text_is_invalid(repo, runner, settings):
    current = RequirementFactory.build(text="x" * (_allowed(settings) + 1))
    repo.get_requirement.return_value = current

    assert (
        await _code(_update(repo, runner, settings, text=f"{current.text}y", included=False))
        == ErrorCode.INVALID_REQUIREMENT
    )
    repo.update_requirement.assert_not_called()


async def test_update_requirement_moving_into_full_category(repo, runner, settings):
    current = RequirementFactory.build(category=Category.MUST_HAVE, included=True)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]

    assert await _code(_update(repo, runner, settings, category=Category.CRITICAL)) == ErrorCode.CATEGORY_FULL
    repo.update_requirement.assert_not_called()


async def test_update_requirement_including_into_full_category(repo, runner, settings):
    current = RequirementFactory.build(category=Category.CRITICAL, included=False)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]

    assert await _code(_update(repo, runner, settings, included=True)) == ErrorCode.CATEGORY_FULL


async def test_update_requirement_excluding_is_always_allowed(repo, runner, settings):
    current = RequirementFactory.build(category=Category.CRITICAL, included=True)
    full = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL])
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *full]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, runner, settings, included=False)

    assert result.included is False


async def test_update_requirement_own_slot_not_counted(repo, runner, settings):
    """A requirement in a full category can change its text: it does not count against itself."""
    current = RequirementFactory.build(category=Category.CRITICAL, included=True)
    others = [
        RequirementFactory.build(category=Category.CRITICAL, included=True)
        for _ in range(CATEGORY_LIMITS[Category.CRITICAL] - 1)
    ]
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current, *others]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, runner, settings, text="other", category=Category.CRITICAL, included=True)

    assert result.text == "other"


async def test_update_requirement_move_to_room_keeps_source_and_quote(repo, runner, settings):
    current = RequirementFactory.build(
        category=Category.MUST_HAVE, included=True, source=RequirementSource.LLM, quote="q", quote_confirmed=False
    )
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]
    repo.update_requirement.side_effect = lambda r: r

    result = await _update(repo, runner, settings, category=Category.CRITICAL)

    assert result == current.model_copy(update={"category": Category.CRITICAL})


# ---- delete_requirement ----


async def test_delete_requirement_not_found(repo, runner):
    repo.get_requirement.return_value = None

    assert await _code(service.delete_requirement(repo, runner, _session(), 5)) == ErrorCode.REQUIREMENT_NOT_FOUND


async def test_delete_requirement_deletes(repo, runner):
    session = _session()
    repo.get_requirement.return_value = RequirementFactory.build()

    await service.delete_requirement(repo, runner, session, 5)

    repo.delete_requirement.assert_awaited_once_with(session.id, 5)


# ---- every change stops the evaluation ----


def _stored(**kwargs: Any) -> Requirement:
    base: dict[str, Any] = {"category": Category.MUST_HAVE, "included": True, "text": "stored"}
    return RequirementFactory.build(**(base | kwargs))


def _full(category: Category) -> list[Requirement]:
    return [_stored(category=category) for _ in range(CATEGORY_LIMITS[category])]


@pytest.mark.parametrize(
    ("change", "write", "expected"),
    [
        pytest.param("add", "add_requirement", ["list", "cancel", "write"], id="add"),
        pytest.param("update", "update_requirement", ["get", "list", "cancel", "write"], id="update"),
        pytest.param("delete", "delete_requirement", ["get", "cancel", "write"], id="delete"),
    ],
)
async def test_change_cancels_the_runner_after_the_checks_and_before_the_write(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, settings, change, write, expected
):
    calls: list[str] = []
    session = _session()
    current = _stored()
    repo.get_requirement.side_effect = _recorder(calls, "get", current)
    repo.list_requirements.side_effect = _recorder(calls, "list", [current])
    runner.cancel.side_effect = _recorder(calls, "cancel")
    getattr(repo, write).side_effect = _recorder(calls, "write", current)
    work: dict[str, Callable[[], Awaitable[Any]]] = {
        "add": lambda: service.add_requirement(repo, runner, session, Category.CRITICAL, "t", settings),
        "update": lambda: _update(repo, runner, settings, session, text="new"),
        "delete": lambda: service.delete_requirement(repo, runner, session, current.id),
    }

    await work[change]()

    assert calls == expected
    runner.cancel.assert_awaited_once_with(session.id)


@pytest.mark.parametrize(
    ("change", "current", "args", "code"),
    [
        pytest.param("add", None, {"text": " "}, ErrorCode.INVALID_REQUIREMENT, id="add_invalid"),
        pytest.param("add", None, {"text": "t"}, ErrorCode.CATEGORY_FULL, id="add_full"),
        pytest.param("update", None, {"text": "t"}, ErrorCode.REQUIREMENT_NOT_FOUND, id="update_unknown"),
        pytest.param("update", _stored(), {"text": " "}, ErrorCode.INVALID_REQUIREMENT, id="update_invalid"),
        pytest.param("update", _stored(), {"category": Category.CRITICAL}, ErrorCode.CATEGORY_FULL, id="update_full"),
        pytest.param("delete", None, {}, ErrorCode.REQUIREMENT_NOT_FOUND, id="delete_unknown"),
    ],
)
async def test_refused_change_neither_cancels_nor_writes(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, settings, change, current, args, code
):
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = _full(Category.CRITICAL)
    work: dict[str, Callable[[], Awaitable[Any]]] = {
        "add": lambda: service.add_requirement(repo, runner, _session(), Category.CRITICAL, args["text"], settings),
        "update": lambda: _update(repo, runner, settings, **args),
        "delete": lambda: service.delete_requirement(repo, runner, _session(), 1),
    }

    assert await _code(work[change]()) == code
    runner.cancel.assert_not_awaited()
    for write in (repo.add_requirement, repo.update_requirement, repo.delete_requirement):
        write.assert_not_awaited()


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({}, id="nothing_given"),
        pytest.param({"text": "stored"}, id="same_text"),
        pytest.param({"text": "  stored  "}, id="padded_text"),
        pytest.param({"category": Category.MUST_HAVE}, id="same_category"),
        pytest.param({"included": True}, id="same_included"),
        pytest.param({"text": "stored", "category": Category.MUST_HAVE, "included": True}, id="all_same"),
    ],
)
async def test_update_without_a_change_neither_cancels_nor_writes(repo, runner, settings, changes):
    current = _stored()
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [current]

    assert await _update(repo, runner, settings, **changes) == current
    runner.cancel.assert_not_awaited()
    repo.update_requirement.assert_not_awaited()
