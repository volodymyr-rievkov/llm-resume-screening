"""Repository against a real SQLite file; SPEC sections 9.1 and 9.2."""

import asyncio
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path

import aiosqlite
import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import (
    Category,
    Rating,
    RatingDraft,
    Requirement,
    RequirementSource,
    Resume,
    ResumeStatus,
)
from llm_resume_screening.domain.rules import CATEGORY_LIMITS
from llm_resume_screening.storage.database import connect
from llm_resume_screening.storage.repository import Repository, ResultsInputs
from tests.integration.conftest import Clock
from tests.shared.factories.domain import NewRequirementFactory, NewResumeFactory, RatingDraftFactory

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


async def test_connect_on_a_file_with_the_old_sessions_table(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "app.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE sessions (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, last_activity_at TEXT NOT NULL, "
        "vacancy_name TEXT, vacancy_text TEXT, requirements_approved INTEGER NOT NULL DEFAULT 0)"
    )
    stamp = clock.current.isoformat()
    old.execute("INSERT INTO sessions VALUES ('old', ?, ?, '', 'vacancy', 1)", (stamp, stamp))
    old.commit()
    old.close()

    conn = await connect(path)
    try:
        repository = Repository(conn, clock)
        stored = await repository.get_session("old")
        created = await repository.create_session()

        assert stored is not None
        assert stored.vacancy_text == "vacancy"
        assert await repository.get_session(created.id) == created
    finally:
        await conn.close()


async def test_connect_on_a_non_sqlite_file_raises_and_leaves_no_thread(tmp_path: Path) -> None:
    path = tmp_path / "app.db"
    path.write_bytes(b"this is not an sqlite database" * 200)
    threads_before = set(threading.enumerate())

    with pytest.raises(sqlite3.DatabaseError):
        await asyncio.wait_for(connect(path), timeout=5)

    await asyncio.sleep(0.2)  # the closed connection's thread needs a moment to finish
    assert [t for t in threading.enumerate() if t not in threads_before and t.is_alive()] == []


async def test_create_and_get_session(repository: Repository, clock: Clock) -> None:
    session = await repository.create_session()

    assert session.created_at == clock.current
    assert session.vacancy_text is None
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


async def test_set_vacancy_clears_requirements(repository: Repository) -> None:
    session = await repository.create_session()
    other = await repository.create_session()
    await repository.add_requirement(session.id, NewRequirementFactory.build())
    await repository.add_requirement(other.id, NewRequirementFactory.build())

    await repository.set_vacancy(session.id, "Title", "New vacancy")

    updated = await repository.get_session(session.id)
    assert updated is not None
    assert (updated.vacancy_name, updated.vacancy_text) == ("Title", "New vacancy")
    assert await repository.list_requirements(session.id) == []
    assert len(await repository.list_requirements(other.id)) == 1


@pytest.mark.parametrize("quote_confirmed", [True, False, None])
async def test_add_requirement_round_trips_fields(repository: Repository, quote_confirmed: bool | None) -> None:
    session = await repository.create_session()
    item = NewRequirementFactory.build(quote_confirmed=quote_confirmed)

    added = await repository.add_requirement(session.id, item)

    assert added.position == 1
    assert added.session_id == session.id
    assert added.included is True
    assert added.model_dump(exclude={"id", "session_id", "position", "included"}) == item.model_dump()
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


async def test_replace_requirements_resets_ratings_and_resumes_of_that_session(
    repository: Repository,
) -> None:
    session_id, resumes = await _session_with_resumes(repository, 3)
    other_id, (other_resume,) = await _session_with_resumes(repository, 1)
    requirements = [await repository.add_requirement(session_id, NewRequirementFactory.build()) for _ in range(2)]
    other_requirement = await repository.add_requirement(other_id, NewRequirementFactory.build())
    await repository.save_ratings(resumes[0].id, _drafts(requirements, 2), "m")
    await repository.save_ratings(other_resume.id, _drafts([other_requirement], 1), "m")
    await repository.set_resume_status(resumes[0].id, ResumeStatus.DONE)
    await repository.set_resume_status(resumes[1].id, ResumeStatus.FAILED, error="x")
    await repository.set_resume_status(other_resume.id, ResumeStatus.DONE)

    await repository.replace_requirements(session_id, NewRequirementFactory.batch(2))

    assert await repository.list_ratings(session_id) == []
    reset = await repository.list_resumes(session_id)
    assert [(r.status, r.error, r.model) for r in reset] == [(ResumeStatus.PENDING, None, None)] * 3
    assert len(await repository.list_ratings(other_id)) == 1
    assert (await repository.list_resumes(other_id))[0].status is ResumeStatus.DONE


async def test_list_requirements_is_ordered_by_position(repository: Repository) -> None:
    session = await repository.create_session()
    added = [await repository.add_requirement(session.id, NewRequirementFactory.build()) for _ in range(3)]

    assert await repository.list_requirements(session.id) == added


async def test_update_requirement_text_stores_a_manual_text_and_keeps_the_quote(repository: Repository) -> None:
    session = await repository.create_session()
    added = await repository.add_requirement(
        session.id,
        NewRequirementFactory.build(source=RequirementSource.LLM, quote="q", quote_confirmed=True),
    )

    await repository.update_requirement_text(session.id, added.id, "Changed")

    changed = added.model_copy(update={"text": "Changed", "source": RequirementSource.MANUAL})
    assert await repository.list_requirements(session.id) == [changed]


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


async def _session_with_resumes(repository: Repository, count: int) -> tuple[str, list[Resume]]:
    session = await repository.create_session()
    resumes = [await repository.add_resume(session.id, NewResumeFactory.build()) for _ in range(count)]
    return session.id, resumes


async def test_add_resume_round_trips_and_assigns_positions(repository: Repository, clock: Clock) -> None:
    session = await repository.create_session()
    item = NewResumeFactory.build()

    first = await repository.add_resume(session.id, item)
    second = await repository.add_resume(session.id, NewResumeFactory.build())

    assert (first.position, second.position) == (1, 2)
    assert first.created_at == clock.current
    assert first.model_dump(exclude={"id", "session_id", "position", "created_at"}) == item.model_dump()
    assert await repository.get_resume(session.id, first.id) == first
    assert await repository.list_resumes(session.id) == [first, second]
    assert await repository.count_resumes(session.id) == 2


async def test_resume_positions_are_not_compacted(repository: Repository) -> None:
    session_id, (first, _) = await _session_with_resumes(repository, 2)
    await repository.delete_resume(session_id, first.id)

    third = await repository.add_resume(session_id, NewResumeFactory.build())

    assert third.position == 3
    assert await repository.count_resumes(session_id) == 2


async def test_find_resume_by_hash_is_scoped_to_session(repository: Repository) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    other = await repository.create_session()

    assert await repository.find_resume_by_hash(session_id, resume.text_hash) == resume
    assert await repository.find_resume_by_hash(other.id, resume.text_hash) is None
    assert await repository.find_resume_by_hash(session_id, "unknown") is None


async def test_duplicate_hash_in_same_session_violates_unique_constraint(repository: Repository) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)

    with pytest.raises(aiosqlite.IntegrityError):
        await repository.add_resume(session_id, NewResumeFactory.build(text_hash=resume.text_hash))

    other = await repository.create_session()
    await repository.add_resume(other.id, NewResumeFactory.build(text_hash=resume.text_hash))


async def test_resume_of_another_session_is_not_found_or_deleted(repository: Repository) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    other = await repository.create_session()

    assert await repository.get_resume(other.id, resume.id) is None
    assert await repository.delete_resume(other.id, resume.id) is False
    assert await repository.get_resume(session_id, resume.id) == resume


async def test_set_vacancy_keeps_and_resets_resumes_and_drops_requirements_and_ratings(
    repository: Repository,
) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    failed = await repository.add_resume(session_id, NewResumeFactory.build())
    other_id, other_resume, other_requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    await repository.save_ratings(failed.id, _drafts(requirements[:1], 1), "m")
    await repository.save_ratings(other_resume.id, _drafts(other_requirements, 1), "m")
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    await repository.set_resume_status(failed.id, ResumeStatus.FAILED, error="x")
    await repository.set_resume_status(other_resume.id, ResumeStatus.DONE)
    other_before = await repository.read_results_inputs(other_id)

    await repository.set_vacancy(session_id, "Title", "New vacancy")

    assert await repository.list_resumes(session_id) == [resume, failed]  # as uploaded: PENDING, no error or model
    assert await repository.list_requirements(session_id) == []
    assert await repository.list_ratings(session_id) == []
    assert await repository.read_results_inputs(other_id) == other_before


async def test_clear_ratings_removes_every_rating_and_resets_the_resumes_of_that_session(
    repository: Repository,
) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    failed = await repository.add_resume(session_id, NewResumeFactory.build())
    other_id, other_resume, other_requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    await repository.save_ratings(failed.id, _drafts(requirements[:1], 1), "m")
    await repository.save_ratings(other_resume.id, _drafts(other_requirements, 1), "m")
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    await repository.set_resume_status(failed.id, ResumeStatus.FAILED, error="x")
    await repository.set_resume_status(other_resume.id, ResumeStatus.DONE)
    other_before = await repository.read_results_inputs(other_id)

    await repository.clear_ratings(session_id)

    assert await repository.list_resumes(session_id) == [resume, failed]  # as uploaded: PENDING, no error or model
    assert await repository.list_requirements(session_id) == requirements
    assert await repository.list_ratings(session_id) == []
    assert await repository.read_results_inputs(other_id) == other_before


async def test_delete_session_cascades_to_resumes(repository: Repository) -> None:
    session_id, _ = await _session_with_resumes(repository, 1)

    await repository.delete_session(session_id)

    assert await repository.list_resumes(session_id) == []


async def test_set_resume_status_writes_the_error_and_keeps_the_model(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")

    for status, error in [
        (ResumeStatus.FAILED, "boom"),
        (ResumeStatus.PENDING, None),
        (ResumeStatus.PROCESSING, None),
        (ResumeStatus.DONE, None),
    ]:
        await repository.set_resume_status(resume.id, status, error=error)

        assert await _resume_state(repository, session_id, resume.id) == (status, error, "m")


async def test_claim_next_pending_takes_lowest_position_and_marks_processing(repository: Repository) -> None:
    session_id, (first, second, third) = await _session_with_resumes(repository, 3)
    await repository.set_resume_status(first.id, ResumeStatus.DONE)

    claimed = await repository.claim_next_pending(session_id)

    assert claimed == second.model_copy(update={"status": ResumeStatus.PROCESSING})
    stored = await repository.get_resume(session_id, second.id)
    assert stored == claimed
    assert await repository.get_resume(session_id, third.id) == third


async def test_claim_next_pending_returns_none_when_nothing_pending(repository: Repository) -> None:
    session_id, _ = await _session_with_resumes(repository, 0)
    assert await repository.claim_next_pending(session_id) is None

    session_id, (resume,) = await _session_with_resumes(repository, 1)
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    assert await repository.claim_next_pending(session_id) is None


async def test_claim_next_pending_is_scoped_to_session(repository: Repository) -> None:
    _, (resume,) = await _session_with_resumes(repository, 1)
    other = await repository.create_session()

    assert await repository.claim_next_pending(other.id) is None
    assert resume.status == ResumeStatus.PENDING


async def test_concurrent_claims_never_return_the_same_resume(repository: Repository) -> None:
    session_id, resumes = await _session_with_resumes(repository, 3)

    claims = await asyncio.gather(*(repository.claim_next_pending(session_id) for _ in range(5)))

    claimed_ids = sorted(claim.id for claim in claims if claim is not None)
    assert claimed_ids == sorted(resume.id for resume in resumes)
    assert sum(claim is None for claim in claims) == 2


async def test_reset_processing_resets_only_processing_resumes(repository: Repository) -> None:
    session_id, (first, second, third) = await _session_with_resumes(repository, 3)
    await repository.set_resume_status(first.id, ResumeStatus.PROCESSING)
    await repository.set_resume_status(second.id, ResumeStatus.DONE)
    await repository.set_resume_status(third.id, ResumeStatus.FAILED, error="x")

    assert await repository.reset_processing() == 1

    statuses = [resume.status for resume in await repository.list_resumes(session_id)]
    assert statuses == [ResumeStatus.PENDING, ResumeStatus.DONE, ResumeStatus.FAILED]
    assert await repository.reset_processing() == 0


async def test_reset_processing_scoped_to_a_session_leaves_other_sessions(repository: Repository) -> None:
    (first_id, (first,)), (second_id, (second,)) = [await _session_with_resumes(repository, 1) for _ in range(2)]
    await repository.set_resume_status(first.id, ResumeStatus.PROCESSING)
    await repository.set_resume_status(second.id, ResumeStatus.PROCESSING)

    assert await repository.reset_processing(first_id) == 1

    assert [r.status for r in await repository.list_resumes(first_id)] == [ResumeStatus.PENDING]
    assert [r.status for r in await repository.list_resumes(second_id)] == [ResumeStatus.PROCESSING]
    assert await repository.reset_processing() == 1
    assert [r.status for r in await repository.list_resumes(second_id)] == [ResumeStatus.PENDING]


async def _rated_resume(repository: Repository) -> tuple[str, Resume, list[Requirement]]:
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    requirements = [await repository.add_requirement(session_id, NewRequirementFactory.build()) for _ in range(2)]
    return session_id, resume, requirements


def _drafts(requirements: list[Requirement], rating: int) -> list[RatingDraft]:
    return [RatingDraftFactory.build(requirement_id=r.id, rating=rating) for r in requirements]


def _ratings(resume: Resume, drafts: list[RatingDraft]) -> list[Rating]:
    return [Rating(resume_id=resume.id, **d.model_dump()) for d in drafts]


async def test_save_ratings_stores_and_lists_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    drafts = [
        RatingDraftFactory.build(requirement_id=requirements[0].id, rating=2, evidence_confirmed=False),
        RatingDraftFactory.build(requirement_id=requirements[1].id, rating=0),
    ]

    await repository.save_ratings(resume.id, drafts, "m")

    ratings = await repository.list_ratings(session_id)
    assert [Rating(resume_id=resume.id, **d.model_dump()) for d in drafts] == ratings


async def test_save_ratings_stores_the_model_without_a_status_write(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)

    await repository.save_ratings(resume.id, _drafts(requirements, 2), "first")
    await repository.save_ratings(resume.id, _drafts(requirements[:1], 1), "second")

    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.PENDING, None, "second")


async def test_save_ratings_replaces_per_requirement_and_keeps_the_others(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    original = _drafts(requirements, 2)
    await repository.save_ratings(resume.id, original[:1], "m")
    await repository.save_ratings(resume.id, original[1:], "m")
    assert await repository.list_ratings(session_id) == _ratings(resume, original)

    replacement = RatingDraftFactory.build(
        requirement_id=requirements[0].id, rating=1, explanation="new", quote="new quote", evidence_confirmed=False
    )
    await repository.save_ratings(resume.id, [replacement], "m")

    assert await repository.list_ratings(session_id) == _ratings(resume, [replacement, original[1]])


async def test_save_ratings_with_no_drafts_changes_nothing(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    original = _drafts(requirements, 2)
    await repository.save_ratings(resume.id, original, "m")

    await repository.save_ratings(resume.id, [], "m")

    assert await repository.list_ratings(session_id) == _ratings(resume, original)


async def test_failed_save_ratings_rolls_back_the_drafts_written_before_the_failure(
    repository: Repository,
) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    original = _drafts(requirements, 2)
    await repository.save_ratings(resume.id, original, "first")
    missing_requirement = max(r.id for r in requirements) + 1000
    drafts = [*_drafts(requirements[:1], 1), RatingDraftFactory.build(requirement_id=missing_requirement)]

    with pytest.raises(aiosqlite.IntegrityError):
        await repository.save_ratings(resume.id, drafts, "second")

    assert await repository.list_ratings(session_id) == _ratings(resume, original)
    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.PENDING, None, "first")


async def test_deleting_resume_or_requirement_cascades_to_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")

    await repository.delete_requirement(session_id, requirements[0].id)
    assert [r.requirement_id for r in await repository.list_ratings(session_id)] == [requirements[1].id]

    await repository.delete_resume(session_id, resume.id)
    assert await repository.list_ratings(session_id) == []


async def test_list_ratings_only_for_given_session(repository: Repository) -> None:
    _, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    other_id, other_resume, other_requirements = await _rated_resume(repository)
    await repository.save_ratings(other_resume.id, _drafts(other_requirements[:1], 2), "m")

    ratings = await repository.list_ratings(other_id)

    assert [(r.resume_id, r.requirement_id) for r in ratings] == [(other_resume.id, other_requirements[0].id)]


async def test_failed_save_ratings_rolls_back_and_keeps_the_previous_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    original = _drafts(requirements, 2)
    await repository.save_ratings(resume.id, original, "m")
    missing_requirement = max(r.id for r in requirements) + 1000

    with pytest.raises(aiosqlite.IntegrityError):
        await repository.save_ratings(resume.id, [RatingDraftFactory.build(requirement_id=missing_requirement)], "m")
    await repository.touch_session(session_id)  # another method must not commit the half-done delete

    ratings = await repository.list_ratings(session_id)
    assert [Rating(resume_id=resume.id, **d.model_dump()) for d in original] == ratings


async def test_concurrent_set_vacancy_and_add_requirement_complete_and_stay_consistent(
    repository: Repository,
) -> None:
    session = await repository.create_session()

    await asyncio.wait_for(
        asyncio.gather(
            repository.set_vacancy(session.id, "Title", "new vacancy"),
            repository.add_requirement(session.id, NewRequirementFactory.build()),
        ),
        timeout=5,
    )

    stored = await repository.get_session(session.id)
    assert stored is not None
    assert stored.vacancy_text == "new vacancy"
    assert len(await repository.list_requirements(session.id)) in (0, 1)  # either order is consistent


@pytest.mark.parametrize(
    ("status", "deleted"),
    [
        (ResumeStatus.PENDING, True),
        (ResumeStatus.DONE, True),
        (ResumeStatus.FAILED, True),
        (ResumeStatus.PROCESSING, False),
    ],
)
async def test_delete_resume_is_conditional_on_not_processing(
    repository: Repository, status: ResumeStatus, deleted: bool
) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    await repository.set_resume_status(resume.id, status)

    assert await repository.delete_resume(session_id, resume.id) is deleted

    assert (await repository.get_resume(session_id, resume.id) is None) is deleted


async def test_delete_resume_of_another_session_or_unknown_id_reports_false(repository: Repository) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    other = await repository.create_session()

    assert await repository.delete_resume(other.id, resume.id) is False
    assert await repository.delete_resume(session_id, resume.id + 100) is False


async def test_read_results_inputs_returns_only_the_session_data_by_position(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    other_id, other_resume, other_requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    await repository.save_ratings(other_resume.id, _drafts(other_requirements, 1), "m")

    inputs = await repository.read_results_inputs(session_id)

    assert inputs == ResultsInputs(
        resumes=await repository.list_resumes(session_id),
        requirements=requirements,
        ratings=await repository.list_ratings(session_id),
    )
    assert [r.id for r in inputs.resumes] == [resume.id]
    assert {rating.resume_id for rating in inputs.ratings} == {resume.id}
    assert other_id != session_id


async def test_read_results_inputs_never_sees_a_replacement_half_way(
    repository: Repository, mocker: MockerFixture
) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    reading, release = asyncio.Event(), asyncio.Event()
    original = repository._list_requirements

    async def gated(sid: str) -> list[Requirement]:
        reading.set()
        await asyncio.wait_for(release.wait(), timeout=5)
        return await original(sid)

    mocker.patch.object(repository, "_list_requirements", side_effect=gated)

    read = asyncio.create_task(repository.read_results_inputs(session_id))
    await asyncio.wait_for(reading.wait(), timeout=5)
    replace = asyncio.create_task(repository.replace_requirements(session_id, NewRequirementFactory.batch(2)))
    await asyncio.wait({replace}, timeout=0.1)  # an unprotected replacement would commit here
    release.set()
    inputs, _ = await asyncio.wait_for(asyncio.gather(read, replace), timeout=5)

    assert [r.status for r in inputs.resumes] == [ResumeStatus.DONE]
    assert [r.id for r in inputs.requirements] == [r.id for r in requirements]
    assert len(inputs.ratings) == len(requirements)


# ---- resume status follows the stored ratings (SPEC section 9.2) ----


async def _resume_state(repository: Repository, session_id: str, resume_id: int) -> tuple[object, ...]:
    resume = await repository.get_resume(session_id, resume_id)
    assert resume is not None
    return resume.status, resume.error, resume.model


async def _done_resume(repository: Repository) -> tuple[str, Resume, list[Requirement]]:
    """A DONE resume rated on both requirements of its session."""
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    item = NewRequirementFactory.build(category=Category.MUST_HAVE)
    requirements = [await repository.add_requirement(session_id, item) for _ in range(2)]
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    return session_id, resume, requirements


def _order(*requirements: Requirement) -> list[tuple[Category, int]]:
    return [(r.category, r.id) for r in requirements]


async def _fill(repository: Repository, session_id: str, category: Category, count: int) -> list[Requirement]:
    item = NewRequirementFactory.build(category=category)
    return [await repository.add_requirement(session_id, item) for _ in range(count)]


async def _included(repository: Repository, session_id: str) -> dict[int, bool]:
    return {r.id: r.included for r in await repository.list_requirements(session_id)}


async def _full_critical(repository: Repository) -> tuple[str, Resume, list[Requirement]]:
    """A DONE resume rated on a full critical category; one more requirement lies below the limit, unrated."""
    session_id, (resume,) = await _session_with_resumes(repository, 1)
    requirements = await _fill(repository, session_id, Category.CRITICAL, CATEGORY_LIMITS[Category.CRITICAL] + 1)
    await repository.save_ratings(resume.id, _drafts(requirements[:-1], 2), "m")
    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    return session_id, resume, requirements


async def _add_within_limit(repository: Repository, session_id: str, _requirements: list[Requirement]) -> None:
    await repository.add_requirement(session_id, NewRequirementFactory.build(category=Category.MUST_HAVE))


async def _change_category(repository: Repository, session_id: str, requirements: list[Requirement]) -> None:
    moved = requirements[0].model_copy(update={"category": Category.CRITICAL})
    await repository.reorder_requirements(session_id, _order(moved, *requirements[1:]))


async def _change_text(repository: Repository, session_id: str, requirements: list[Requirement]) -> None:
    await repository.update_requirement_text(session_id, requirements[0].id, requirements[0].text + " changed")


async def _delete_one(repository: Repository, session_id: str, requirements: list[Requirement]) -> None:
    await repository.delete_requirement(session_id, requirements[0].id)


async def _delete_all(repository: Repository, session_id: str, requirements: list[Requirement]) -> None:
    for requirement in requirements:
        await repository.delete_requirement(session_id, requirement.id)


@pytest.mark.parametrize(
    ("edit", "status"),
    [
        (_add_within_limit, ResumeStatus.PENDING),
        (_change_category, ResumeStatus.DONE),
        (_change_text, ResumeStatus.PENDING),
        (_delete_one, ResumeStatus.DONE),
        (_delete_all, ResumeStatus.PENDING),
    ],
)
async def test_requirement_edit_refreshes_the_status_of_a_rated_resume(
    repository: Repository,
    edit: Callable[[Repository, str, list[Requirement]], Awaitable[None]],
    status: ResumeStatus,
) -> None:
    session_id, resume, requirements = await _done_resume(repository)

    await edit(repository, session_id, requirements)

    assert await _resume_state(repository, session_id, resume.id) == (status, None, "m")


async def test_adding_past_the_limit_keeps_a_rated_resume_done(repository: Repository) -> None:
    session_id, resume, _ = await _full_critical(repository)

    added = await repository.add_requirement(session_id, NewRequirementFactory.build(category=Category.CRITICAL))

    assert added.included is False
    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.DONE, None, "m")


@pytest.mark.parametrize(("rate_extra", "status"), [(False, ResumeStatus.PENDING), (True, ResumeStatus.DONE)])
async def test_promotion_makes_a_resume_pending_only_for_an_unrated_requirement(
    repository: Repository, rate_extra: bool, status: ResumeStatus
) -> None:
    session_id, resume, requirements = await _full_critical(repository)
    if rate_extra:
        await repository.save_ratings(resume.id, _drafts(requirements[-1:], 2), "m")

    await repository.reorder_requirements(session_id, _order(requirements[-1], *requirements[:-1]))

    assert await _resume_state(repository, session_id, resume.id) == (status, None, "m")


@pytest.mark.parametrize(("category", "limit"), list(CATEGORY_LIMITS.items()))
async def test_only_requirements_up_to_the_category_limit_are_included(
    repository: Repository, category: Category, limit: int
) -> None:
    session = await repository.create_session()

    added = await _fill(repository, session.id, category, limit)
    assert [r.included for r in added] == [True] * limit
    over = await _fill(repository, session.id, category, 1)

    assert [r.included for r in over] == [False]
    assert [r.included for r in await repository.list_requirements(session.id)] == [True] * limit + [False]


@pytest.mark.parametrize(("category", "limit"), list(CATEGORY_LIMITS.items()))
async def test_replaced_requirements_past_the_limit_are_not_included(
    repository: Repository, category: Category, limit: int
) -> None:
    session = await repository.create_session()
    items = NewRequirementFactory.batch(limit + 1, category=category)

    stored = await repository.replace_requirements(session.id, items)

    assert [r.included for r in stored] == [True] * limit + [False]
    assert await repository.list_requirements(session.id) == stored


async def test_deleting_an_included_requirement_promotes_the_next_one(repository: Repository) -> None:
    session_id, _, requirements = await _full_critical(repository)

    await repository.delete_requirement(session_id, requirements[0].id)

    assert await _included(repository, session_id) == {r.id: True for r in requirements[1:]}


async def test_moving_into_a_full_category_pushes_the_last_out_and_moving_out_promotes(
    repository: Repository,
) -> None:
    session_id, _, critical = await _full_critical(repository)
    (other,) = await _fill(repository, session_id, Category.NICE_TO_HAVE, 1)
    moved_in = other.model_copy(update={"category": Category.CRITICAL})
    *included, last, below = critical

    await repository.reorder_requirements(session_id, _order(moved_in, *included, last, below))
    flags = await _included(repository, session_id)
    assert (flags[other.id], flags[last.id], flags[below.id]) == (True, False, False)

    await repository.reorder_requirements(session_id, _order(*included, last, below, other))
    flags = await _included(repository, session_id)
    assert (flags[other.id], flags[last.id], flags[below.id]) == (True, True, False)


async def test_reorder_writes_order_categories_and_positions_that_survive_a_reload(
    tmp_path: Path, clock: Clock
) -> None:
    path = tmp_path / "app.db"
    conn = await connect(path)
    repository = Repository(conn, clock)
    session = await repository.create_session()
    item = NewRequirementFactory.build(
        category=Category.MUST_HAVE, source=RequirementSource.LLM, quote="q", quote_confirmed=True
    )
    first, second, third = [await repository.add_requirement(session.id, item) for _ in range(3)]
    moved = third.model_copy(update={"category": Category.CRITICAL})
    await repository.reorder_requirements(session.id, _order(moved, second, first))
    await conn.close()

    conn = await connect(path)
    try:
        stored = await Repository(conn, clock).list_requirements(session.id)
    finally:
        await conn.close()

    assert [(r.id, r.position, r.category) for r in stored] == [
        (third.id, 1, Category.CRITICAL),
        (second.id, 2, Category.MUST_HAVE),
        (first.id, 3, Category.MUST_HAVE),
    ]
    assert {(r.source, r.quote, r.quote_confirmed, r.text) for r in stored} == {
        (RequirementSource.LLM, "q", True, item.text)
    }


async def test_reorder_leaves_other_sessions_untouched(repository: Repository) -> None:
    session_id, _, requirements = await _done_resume(repository)
    other_id, other_resume, other_requirements = await _full_critical(repository)
    before = await repository.list_requirements(other_id)
    foreign = other_requirements[0].model_copy(update={"category": Category.NICE_TO_HAVE})

    await repository.reorder_requirements(session_id, _order(foreign, *reversed(requirements)))

    assert await repository.list_requirements(other_id) == before
    assert await _resume_state(repository, other_id, other_resume.id) == (ResumeStatus.DONE, None, "m")


@pytest.mark.parametrize("status", [ResumeStatus.PENDING, ResumeStatus.FAILED])
async def test_resume_is_done_when_the_only_unrated_requirement_drops_below_the_limit(
    repository: Repository, status: ResumeStatus
) -> None:
    session_id, resume, requirements = await _full_critical(repository)
    promoted = _order(requirements[-1], *requirements[:-1])
    await repository.reorder_requirements(session_id, promoted)
    error = "x" if status is ResumeStatus.FAILED else None
    await repository.set_resume_status(resume.id, status, error=error)

    await repository.reorder_requirements(session_id, promoted)  # unchanged: still incomplete
    assert await _resume_state(repository, session_id, resume.id) == (status, error, "m")

    await repository.reorder_requirements(session_id, _order(*requirements))
    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.DONE, None, "m")


async def test_unrated_requirements_need_a_done_resume_without_their_rating(repository: Repository) -> None:
    session_id, resume, requirements = await _done_resume(repository)
    await repository.add_resume(session_id, NewResumeFactory.build())  # PENDING and unrated: ignored
    assert await repository.list_unrated_requirement_ids(session_id) == set()

    (missing,) = await _fill(repository, session_id, Category.NICE_TO_HAVE, 1)
    assert await repository.list_unrated_requirement_ids(session_id) == set()  # no DONE resume left

    await repository.set_resume_status(resume.id, ResumeStatus.DONE)
    assert await repository.list_unrated_requirement_ids(session_id) == {missing.id}
    assert requirements[0].id not in await repository.list_unrated_requirement_ids(session_id)


async def test_unrated_requirements_are_empty_without_done_resumes_and_scoped_to_the_session(
    repository: Repository,
) -> None:
    session = await repository.create_session()
    await _fill(repository, session.id, Category.CRITICAL, 2)
    other_id, _, _ = await _full_critical(repository)

    assert await repository.list_unrated_requirement_ids(session.id) == set()
    assert len(await repository.list_unrated_requirement_ids(other_id)) == 1


async def test_changed_text_deletes_only_the_ratings_of_that_requirement(repository: Repository) -> None:
    session_id, resume, requirements = await _done_resume(repository)

    await _change_text(repository, session_id, requirements)

    assert await repository.list_rated_requirement_ids(resume.id) == {requirements[1].id}


async def test_update_through_another_session_keeps_the_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _done_resume(repository)
    other = await repository.create_session()

    await repository.update_requirement_text(other.id, requirements[0].id, "Changed")

    assert await repository.list_rated_requirement_ids(resume.id) == {r.id for r in requirements}
    assert await repository.get_requirement(session_id, requirements[0].id) == requirements[0]


async def test_refresh_never_touches_processing_resumes_or_other_sessions(repository: Repository) -> None:
    session_id, resume, requirements = await _done_resume(repository)
    incomplete = await repository.add_resume(session_id, NewResumeFactory.build())
    await repository.set_resume_status(resume.id, ResumeStatus.PROCESSING)
    await repository.set_resume_status(incomplete.id, ResumeStatus.PROCESSING)
    other_id, other_resume, _ = await _done_resume(repository)
    await repository.set_resume_status(other_resume.id, ResumeStatus.FAILED, error="x")

    await repository.reorder_requirements(session_id, _order(*reversed(requirements)))  # `resume` is complete here
    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.PROCESSING, None, "m")
    await _add_within_limit(repository, session_id, requirements)

    assert await _resume_state(repository, session_id, resume.id) == (ResumeStatus.PROCESSING, None, "m")
    assert await _resume_state(repository, session_id, incomplete.id) == (ResumeStatus.PROCESSING, None, None)
    assert await _resume_state(repository, other_id, other_resume.id) == (ResumeStatus.FAILED, "x", "m")


async def test_requeue_failed_moves_only_failed_resumes_of_the_session(repository: Repository) -> None:
    session_id, resumes = await _session_with_resumes(repository, 4)
    statuses = [ResumeStatus.FAILED, ResumeStatus.FAILED, ResumeStatus.DONE, ResumeStatus.PROCESSING]
    for resume, status in zip(resumes, statuses, strict=True):
        await repository.save_ratings(resume.id, [], "m")
        await repository.set_resume_status(resume.id, status, error="x")
    other_id, (other_resume,) = await _session_with_resumes(repository, 1)
    await repository.set_resume_status(other_resume.id, ResumeStatus.FAILED, error="x")

    assert await repository.requeue_failed(session_id) == 2

    states = [await _resume_state(repository, session_id, r.id) for r in resumes]
    assert states == [
        (ResumeStatus.PENDING, None, "m"),
        (ResumeStatus.PENDING, None, "m"),
        (ResumeStatus.DONE, "x", "m"),
        (ResumeStatus.PROCESSING, "x", "m"),
    ]
    assert await _resume_state(repository, other_id, other_resume.id) == (ResumeStatus.FAILED, "x", None)
    assert await repository.requeue_failed(session_id) == 0


async def test_list_rated_requirement_ids_is_scoped_to_the_resume(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    second = await repository.add_resume(session_id, NewResumeFactory.build())
    await repository.save_ratings(resume.id, _drafts(requirements[:1], 2), "m")

    assert await repository.list_rated_requirement_ids(resume.id) == {requirements[0].id}
    assert await repository.list_rated_requirement_ids(second.id) == set()


async def test_vacancy_name_and_shortened_flag_survive_a_reload(tmp_path: Path, clock: Clock) -> None:
    path = tmp_path / "app.db"
    conn = await connect(path)
    repository = Repository(conn, clock)
    session = await repository.create_session()
    await repository.set_vacancy(session.id, "Title", "vacancy")
    cut = await repository.add_resume(session.id, NewResumeFactory.build(shortened=True))
    whole = await repository.add_resume(session.id, NewResumeFactory.build(shortened=False))
    await conn.close()

    conn = await connect(path)
    try:
        reloaded = Repository(conn, clock)
        stored = await reloaded.get_session(session.id)
        assert stored is not None
        assert (stored.vacancy_name, stored.vacancy_text) == ("Title", "vacancy")
        assert [r.shortened for r in await reloaded.list_resumes(session.id)] == [True, False]
        assert await reloaded.list_resumes(session.id) == [cut, whole]
    finally:
        await conn.close()


async def test_set_vacancy_name_keeps_requirements_and_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.set_vacancy(session_id, "Old", "vacancy")
    requirements = [await repository.add_requirement(session_id, NewRequirementFactory.build()) for _ in range(2)]
    await repository.save_ratings(resume.id, _drafts(requirements, 2), "m")
    before = await repository.read_results_inputs(session_id)

    await repository.set_vacancy_name(session_id, "New")

    session = await repository.get_session(session_id)
    assert session is not None
    assert (session.vacancy_name, session.vacancy_text) == ("New", "vacancy")
    assert await repository.read_results_inputs(session_id) == before
    assert len(before.ratings) == len(requirements)
