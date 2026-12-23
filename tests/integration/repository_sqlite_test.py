"""Repository against a real SQLite file; SPEC sections 9.1 and 9.2."""

from datetime import timedelta
from pathlib import Path

import aiosqlite
import pytest

from llm_resume_screening.domain.models import Category
from llm_resume_screening.storage.database import connect
from llm_resume_screening.storage.repository import Repository
from tests.integration.conftest import Clock
from tests.shared.factories.domain import NewRequirementFactory

TTL = timedelta(hours=24)


async def _scalar(conn: aiosqlite.Connection, sql: str) -> object:
    async with conn.execute(sql) as cursor:
        row = await cursor.fetchone()
    assert row is not None
    return row[0]


async def test_connect_twice_keeps_data_and_enables_foreign_keys_and_wal(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "app.db"
    first = await connect(path)
    await first.execute("INSERT INTO sessions (id, created_at, last_activity_at) VALUES ('s', 'a', 'a')")
    await first.commit()
    await first.close()

    second = await connect(path)
    try:
        assert await _scalar(second, "SELECT COUNT(*) FROM sessions") == 1
        assert await _scalar(second, "PRAGMA foreign_keys") == 1
        assert await _scalar(second, "PRAGMA journal_mode") == "wal"
    finally:
        await second.close()


async def test_create_and_get_session(repository: Repository, clock: Clock) -> None:
    session = await repository.create_session()

    assert session.created_at == clock.current
    assert session.vacancy_text is None
    assert session.requirements_approved is False
    assert await repository.get_session(session.id) == session
    assert await repository.get_session("missing") is None


async def test_touch_session_updates_last_activity_only(repository: Repository, clock: Clock) -> None:
    session = await repository.create_session()
    clock.current += timedelta(minutes=5)

    await repository.touch_session(session.id)

    touched = await repository.get_session(session.id)
    assert touched is not None
    assert touched.last_activity_at == clock.current
    assert touched.created_at == session.created_at


async def test_delete_session_cascades_to_requirements(repository: Repository) -> None:
    session = await repository.create_session()
    await repository.add_requirement(session.id, NewRequirementFactory.build())

    await repository.delete_session(session.id)

    assert await repository.get_session(session.id) is None
    assert await repository.list_requirements(session.id) == []


async def test_delete_expired_sessions_keeps_exactly_ttl_and_deletes_older(
    repository: Repository, clock: Clock
) -> None:
    session = await repository.create_session()
    clock.current += TTL
    assert await repository.delete_expired_sessions(TTL) == 0
    assert await repository.get_session(session.id) is not None

    clock.current += timedelta(seconds=1)
    assert await repository.delete_expired_sessions(TTL) == 1
    assert await repository.get_session(session.id) is None


async def test_set_vacancy_clears_requirements_and_approval(repository: Repository) -> None:
    session = await repository.create_session()
    other = await repository.create_session()
    await repository.add_requirement(session.id, NewRequirementFactory.build())
    await repository.add_requirement(other.id, NewRequirementFactory.build())
    await repository.set_requirements_approved(session.id, True)

    await repository.set_vacancy(session.id, "New vacancy")

    updated = await repository.get_session(session.id)
    assert updated is not None
    assert updated.vacancy_text == "New vacancy"
    assert updated.requirements_approved is False
    assert await repository.list_requirements(session.id) == []
    assert len(await repository.list_requirements(other.id)) == 1


async def test_set_requirements_approved_toggles_flag(repository: Repository) -> None:
    session = await repository.create_session()

    await repository.set_requirements_approved(session.id, True)
    approved = await repository.get_session(session.id)
    await repository.set_requirements_approved(session.id, False)
    unapproved = await repository.get_session(session.id)

    assert approved is not None
    assert unapproved is not None
    assert approved.requirements_approved is True
    assert unapproved.requirements_approved is False


@pytest.mark.parametrize("quote_confirmed", [True, False, None])
async def test_add_requirement_round_trips_fields(repository: Repository, quote_confirmed: bool | None) -> None:
    session = await repository.create_session()
    item = NewRequirementFactory.build(quote_confirmed=quote_confirmed)

    added = await repository.add_requirement(session.id, item)

    assert added.position == 1
    assert added.session_id == session.id
    assert added.model_dump(exclude={"id", "session_id", "position"}) == item.model_dump()
    assert await repository.get_requirement(session.id, added.id) == added


async def test_positions_are_max_plus_one_and_not_compacted(repository: Repository) -> None:
    session = await repository.create_session()
    first = await repository.add_requirement(session.id, NewRequirementFactory.build())
    second = await repository.add_requirement(session.id, NewRequirementFactory.build())
    await repository.delete_requirement(session.id, first.id)

    third = await repository.add_requirement(session.id, NewRequirementFactory.build())

    assert [r.position for r in await repository.list_requirements(session.id)] == [second.position, 3]
    assert third.position == 3


async def test_positions_are_per_session(repository: Repository) -> None:
    first = await repository.create_session()
    second = await repository.create_session()
    await repository.add_requirement(first.id, NewRequirementFactory.build())

    added = await repository.add_requirement(second.id, NewRequirementFactory.build())

    assert added.position == 1


async def test_replace_requirements_swaps_all_and_restarts_positions(repository: Repository) -> None:
    session = await repository.create_session()
    await repository.add_requirement(session.id, NewRequirementFactory.build())
    await repository.add_requirement(session.id, NewRequirementFactory.build())
    items = NewRequirementFactory.batch(3)

    replaced = await repository.replace_requirements(session.id, items)

    assert [r.position for r in replaced] == [1, 2, 3]
    assert [r.text for r in replaced] == [i.text for i in items]
    assert await repository.list_requirements(session.id) == replaced


async def test_list_requirements_is_ordered_by_position(repository: Repository) -> None:
    session = await repository.create_session()
    added = [await repository.add_requirement(session.id, NewRequirementFactory.build()) for _ in range(3)]

    assert await repository.list_requirements(session.id) == added


async def test_update_requirement_persists_changes(repository: Repository) -> None:
    session = await repository.create_session()
    added = await repository.add_requirement(
        session.id, NewRequirementFactory.build(category=Category.MUST_HAVE, included=True)
    )
    changed = added.model_copy(update={"category": Category.CRITICAL, "text": "Changed", "included": False})

    result = await repository.update_requirement(changed)

    assert result == changed
    assert await repository.get_requirement(session.id, added.id) == changed


async def test_delete_requirement_removes_only_that_one(repository: Repository) -> None:
    session = await repository.create_session()
    first = await repository.add_requirement(session.id, NewRequirementFactory.build())
    second = await repository.add_requirement(session.id, NewRequirementFactory.build())

    await repository.delete_requirement(session.id, first.id)

    assert await repository.list_requirements(session.id) == [second]


async def test_requirement_of_another_session_is_not_found_or_touched(repository: Repository) -> None:
    owner = await repository.create_session()
    other = await repository.create_session()
    added = await repository.add_requirement(owner.id, NewRequirementFactory.build())

    assert await repository.get_requirement(other.id, added.id) is None
    await repository.delete_requirement(other.id, added.id)
    assert await repository.get_requirement(owner.id, added.id) == added
