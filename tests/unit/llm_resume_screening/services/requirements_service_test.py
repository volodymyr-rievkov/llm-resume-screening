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


async def test_run_extraction_stores_every_item_in_returned_order_as_llm(repo, runner, mocker, settings):
    items = [_extracted(Category.CRITICAL, f"c{i}") for i in range(CATEGORY_LIMITS[Category.CRITICAL] + 2)]
    items.insert(1, _extracted(Category.NICE_TO_HAVE, "n0"))
    extract = mocker.patch.object(service, "extract_requirements", return_value=items)
    repo.list_requirements.return_value = []
    client, session, sleep = mocker.Mock(), _session(), mocker.Mock()

    await service.run_extraction(repo, client, runner, session, settings, sleep=sleep)

    extract.assert_awaited_once_with(client, session.vacancy_text, settings, sleep)
    session_id, new_items = repo.replace_requirements.await_args.args
    assert session_id == session.id
    assert [i.text for i in new_items] == [i.text for i in items]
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

    await service.add_requirement(repo, runner, session, Category.CRITICAL, "  Python  ", settings)

    repo.add_requirement.assert_awaited_once_with(
        session.id,
        NewRequirement(
            category=Category.CRITICAL,
            text="Python",
            quote=None,
            quote_confirmed=None,
            source=RequirementSource.MANUAL,
        ),
    )


@pytest.mark.parametrize("offset", [None, "plain", "tolerance"])
async def test_add_requirement_length_boundaries(repo, runner, settings, offset):
    settings = SettingsFactory.build(max_requirement_chars=100, length_tolerance_percent=5)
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


async def test_add_requirement_to_a_full_category_is_stored(repo, runner, settings):
    repo.list_requirements.return_value = _full(Category.CRITICAL)

    await service.add_requirement(repo, runner, _session(), Category.CRITICAL, "t", settings)

    repo.add_requirement.assert_awaited_once()


# ---- update_requirement ----


async def test_update_requirement_not_found(repo, runner, settings):
    repo.get_requirement.return_value = None

    assert (
        await _code(service.update_requirement(repo, runner, _session(), 1, "t", settings))
        == ErrorCode.REQUIREMENT_NOT_FOUND
    )


async def test_update_requirement_writes_the_stripped_text(repo, runner, settings):
    session, current = _session(), _stored()
    repo.get_requirement.return_value = current

    await service.update_requirement(repo, runner, session, current.id, "  new  ", settings)

    repo.update_requirement_text.assert_awaited_once_with(session.id, current.id, "new")


@pytest.mark.parametrize("text", ["", "   ", "x" * 1000])
async def test_update_requirement_invalid_text(repo, runner, settings, text):
    repo.get_requirement.return_value = RequirementFactory.build()

    assert (
        await _code(service.update_requirement(repo, runner, _session(), 1, text, settings))
        == ErrorCode.INVALID_REQUIREMENT
    )
    repo.update_requirement_text.assert_not_called()


@pytest.mark.parametrize(
    ("stored", "sent"),
    [
        pytest.param("stored", "stored", id="same"),
        pytest.param("stored", "  stored  ", id="padded"),
        pytest.param("x" * 1000, "x" * 1000, id="over_long"),
        pytest.param("x" * 1000, f" {'x' * 1000} ", id="over_long_padded"),
    ],
)
async def test_update_with_the_same_text_changes_nothing(repo, runner, settings, stored, sent):
    repo.get_requirement.return_value = _stored(text=stored)

    await service.update_requirement(repo, runner, _session(), 1, sent, settings)

    runner.cancel.assert_not_awaited()
    repo.update_requirement_text.assert_not_awaited()


async def test_update_requirement_changed_over_long_text_is_invalid(repo, runner, settings):
    current = _stored(text="x" * (_allowed(settings) + 1))
    repo.get_requirement.return_value = current

    assert (
        await _code(service.update_requirement(repo, runner, _session(), 1, f"{current.text}y", settings))
        == ErrorCode.INVALID_REQUIREMENT
    )
    repo.update_requirement_text.assert_not_called()


# ---- reorder_requirements ----


def _three() -> list[Requirement]:
    """Critical 1, then must have 2 and 3."""
    return [
        _stored(id=1, position=1, category=Category.CRITICAL),
        _stored(id=2, position=2),
        _stored(id=3, position=3),
    ]


def _lists(critical: list[int], must_have: list[int], nice_to_have: list[int]) -> service.RequirementsOrder:
    return service.RequirementsOrder(critical=critical, must_have=must_have, nice_to_have=nice_to_have)


@pytest.mark.parametrize(
    "order",
    [
        pytest.param(_lists([1], [2], []), id="missing"),
        pytest.param(_lists([1], [2, 3, 4], []), id="unknown"),
        pytest.param(_lists([1], [2, 3], [1]), id="repeated"),
        pytest.param(_lists([1], [2, 2], []), id="repeated_instead_of_missing"),
        pytest.param(_lists([], [], []), id="empty"),
    ],
)
async def test_reorder_with_other_ids_is_refused_without_cancelling(repo, runner, order):
    repo.list_requirements.return_value = _three()

    assert await _code(service.reorder_requirements(repo, runner, _session(), order)) == ErrorCode.REQUIREMENTS_CHANGED
    runner.cancel.assert_not_awaited()
    repo.reorder_requirements.assert_not_awaited()


async def test_reorder_to_the_stored_order_neither_cancels_nor_writes(repo, runner):
    repo.list_requirements.return_value = _three()

    await service.reorder_requirements(repo, runner, _session(), _lists([1], [2, 3], []))

    runner.cancel.assert_not_awaited()
    repo.reorder_requirements.assert_not_awaited()


@pytest.mark.parametrize(
    ("order", "written"),
    [
        pytest.param(
            _lists([1], [3, 2], []),
            [(Category.CRITICAL, 1), (Category.MUST_HAVE, 3), (Category.MUST_HAVE, 2)],
            id="within_a_category",
        ),
        pytest.param(
            _lists([], [2, 3], [1]),
            [(Category.MUST_HAVE, 2), (Category.MUST_HAVE, 3), (Category.NICE_TO_HAVE, 1)],
            id="to_another_category",
        ),
    ],
)
async def test_reorder_writes_the_new_order(repo, runner, order, written):
    session = _session()
    repo.list_requirements.return_value = _three()

    await service.reorder_requirements(repo, runner, session, order)

    repo.reorder_requirements.assert_awaited_once_with(session.id, written)


# ---- delete_requirement ----


@pytest.mark.parametrize("stored", [[], [1], [1, 2]])
async def test_delete_requirement_not_found(repo, runner, stored):
    repo.list_requirements.return_value = [_stored(id=i) for i in stored]

    assert await _code(service.delete_requirement(repo, runner, _session(), 5)) == ErrorCode.REQUIREMENT_NOT_FOUND


async def test_delete_requirement_deletes(repo, runner):
    session = _session()
    repo.list_requirements.return_value = [_stored(id=5), _stored(id=6)]

    await service.delete_requirement(repo, runner, session, 5)

    repo.delete_requirement.assert_awaited_once_with(session.id, 5)


async def test_delete_of_the_only_requirement_is_refused(repo, runner):
    repo.list_requirements.return_value = [_stored(id=5)]

    assert await _code(service.delete_requirement(repo, runner, _session(), 5)) == ErrorCode.LAST_REQUIREMENT
    runner.cancel.assert_not_awaited()
    repo.delete_requirement.assert_not_awaited()


# ---- every change stops the evaluation ----


def _stored(**kwargs: Any) -> Requirement:
    base: dict[str, Any] = {"category": Category.MUST_HAVE, "text": "stored"}
    return RequirementFactory.build(**(base | kwargs))


def _full(category: Category) -> list[Requirement]:
    return [_stored(category=category) for _ in range(CATEGORY_LIMITS[category])]


@pytest.mark.parametrize(
    ("change", "write", "expected"),
    [
        pytest.param("add", "add_requirement", ["cancel", "write"], id="add"),
        pytest.param("update", "update_requirement_text", ["get", "cancel", "write"], id="update"),
        pytest.param("reorder", "reorder_requirements", ["list", "cancel", "write"], id="reorder"),
        pytest.param("delete", "delete_requirement", ["list", "cancel", "write"], id="delete"),
    ],
)
async def test_change_cancels_the_runner_after_the_checks_and_before_the_write(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, settings, change, write, expected
):
    calls: list[str] = []
    session = _session()
    stored = _three()
    repo.get_requirement.side_effect = _recorder(calls, "get", stored[0])
    repo.list_requirements.side_effect = _recorder(calls, "list", stored)
    runner.cancel.side_effect = _recorder(calls, "cancel")
    getattr(repo, write).side_effect = _recorder(calls, "write")
    work: dict[str, Callable[[], Awaitable[Any]]] = {
        "add": lambda: service.add_requirement(repo, runner, session, Category.CRITICAL, "t", settings),
        "update": lambda: service.update_requirement(repo, runner, session, 1, "new", settings),
        "reorder": lambda: service.reorder_requirements(repo, runner, session, _lists([1], [3, 2], [])),
        "delete": lambda: service.delete_requirement(repo, runner, session, 1),
    }

    await work[change]()

    assert calls == expected
    runner.cancel.assert_awaited_once_with(session.id)


@pytest.mark.parametrize(
    ("change", "current", "text", "code"),
    [
        pytest.param("add", None, " ", ErrorCode.INVALID_REQUIREMENT, id="add_invalid"),
        pytest.param("update", None, "t", ErrorCode.REQUIREMENT_NOT_FOUND, id="update_unknown"),
        pytest.param("update", _stored(), " ", ErrorCode.INVALID_REQUIREMENT, id="update_invalid"),
        pytest.param("reorder", None, "", ErrorCode.REQUIREMENTS_CHANGED, id="reorder_stale"),
        pytest.param("delete", None, "", ErrorCode.REQUIREMENT_NOT_FOUND, id="delete_unknown"),
        pytest.param("delete_only", None, "", ErrorCode.LAST_REQUIREMENT, id="delete_last"),
    ],
)
async def test_refused_change_neither_cancels_nor_writes(  # noqa: PLR0913, PLR0917 - fixtures + params
    repo, runner, settings, change, current, text, code
):
    repo.get_requirement.return_value = current
    repo.list_requirements.return_value = [_stored(id=1)]
    work: dict[str, Callable[[], Awaitable[Any]]] = {
        "add": lambda: service.add_requirement(repo, runner, _session(), Category.CRITICAL, text, settings),
        "update": lambda: service.update_requirement(repo, runner, _session(), 1, text, settings),
        "reorder": lambda: service.reorder_requirements(repo, runner, _session(), _lists([2], [], [])),
        "delete": lambda: service.delete_requirement(repo, runner, _session(), 2),
        "delete_only": lambda: service.delete_requirement(repo, runner, _session(), 1),
    }

    assert await _code(work[change]()) == code
    runner.cancel.assert_not_awaited()
    for write in (
        repo.add_requirement,
        repo.update_requirement_text,
        repo.reorder_requirements,
        repo.delete_requirement,
    ):
        write.assert_not_awaited()
