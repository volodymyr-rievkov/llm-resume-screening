"""Repository against a real SQLite file; SPEC sections 9.1 and 9.2."""

import asyncio
import sqlite3
import threading
from datetime import timedelta
from pathlib import Path

import aiosqlite
import pytest
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import Category, Rating, RatingDraft, Requirement, Resume, ResumeStatus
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


async def _is_approved(repository: Repository, session_id: str) -> bool:
    session = await repository.get_session(session_id)
    assert session is not None
    return session.requirements_approved


async def test_replace_requirements_resets_ratings_resumes_and_approval_of_that_session(
    repository: Repository,
) -> None:
    session_id, resumes = await _session_with_resumes(repository, 3)
    other_id, (other_resume,) = await _session_with_resumes(repository, 1)
    requirements = [await repository.add_requirement(session_id, NewRequirementFactory.build()) for _ in range(2)]
    other_requirement = await repository.add_requirement(other_id, NewRequirementFactory.build())
    await repository.save_ratings(resumes[0].id, _drafts(requirements, 2))
    await repository.save_ratings(other_resume.id, _drafts([other_requirement], 1))
    await repository.set_resume_status(resumes[0].id, ResumeStatus.DONE, model="m")
    await repository.set_resume_status(resumes[1].id, ResumeStatus.FAILED, error="x")
    await repository.set_requirements_approved(session_id, approved=True)
    await repository.set_requirements_approved(other_id, approved=True)
    await repository.set_resume_status(other_resume.id, ResumeStatus.DONE, model="m")

    await repository.replace_requirements(session_id, NewRequirementFactory.batch(2))

    assert await repository.list_ratings(session_id) == []
    reset = await repository.list_resumes(session_id)
    assert [(r.status, r.error, r.model) for r in reset] == [(ResumeStatus.PENDING, None, None)] * 3
    assert await _is_approved(repository, session_id) is False
    assert len(await repository.list_ratings(other_id)) == 1
    assert (await repository.list_resumes(other_id))[0].status is ResumeStatus.DONE
    assert await _is_approved(repository, other_id) is True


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


async def test_set_vacancy_clears_resumes(repository: Repository) -> None:
    session_id, _ = await _session_with_resumes(repository, 2)
    other_id, _ = await _session_with_resumes(repository, 1)

    await repository.set_vacancy(session_id, "New vacancy")

    assert await repository.count_resumes(session_id) == 0
    assert await repository.count_resumes(other_id) == 1


async def test_delete_session_cascades_to_resumes(repository: Repository) -> None:
    session_id, _ = await _session_with_resumes(repository, 1)

    await repository.delete_session(session_id)

    assert await repository.list_resumes(session_id) == []


async def test_set_resume_status_with_and_without_error_and_model(repository: Repository) -> None:
    session_id, (resume,) = await _session_with_resumes(repository, 1)

    await repository.set_resume_status(resume.id, ResumeStatus.FAILED, error="boom", model="m")
    failed = await repository.get_resume(session_id, resume.id)
    await repository.set_resume_status(resume.id, ResumeStatus.PENDING)
    reset = await repository.get_resume(session_id, resume.id)

    assert failed is not None
    assert (failed.status, failed.error, failed.model) == (ResumeStatus.FAILED, "boom", "m")
    assert reset is not None
    assert (reset.status, reset.error, reset.model) == (ResumeStatus.PENDING, None, None)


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


async def test_save_ratings_stores_and_lists_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    drafts = [
        RatingDraftFactory.build(requirement_id=requirements[0].id, rating=2, evidence_confirmed=False),
        RatingDraftFactory.build(requirement_id=requirements[1].id, rating=0),
    ]

    await repository.save_ratings(resume.id, drafts)

    ratings = await repository.list_ratings(session_id)
    assert [Rating(resume_id=resume.id, **d.model_dump()) for d in drafts] == ratings


async def test_save_ratings_replaces_existing_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2))
    replacement = _drafts(requirements[:1], 1)

    await repository.save_ratings(resume.id, replacement)

    ratings = await repository.list_ratings(session_id)
    assert [Rating(resume_id=resume.id, **d.model_dump()) for d in replacement] == ratings


async def test_deleting_resume_or_requirement_cascades_to_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2))

    await repository.delete_requirement(session_id, requirements[0].id)
    assert [r.requirement_id for r in await repository.list_ratings(session_id)] == [requirements[1].id]

    await repository.delete_resume(session_id, resume.id)
    assert await repository.list_ratings(session_id) == []


async def test_list_ratings_only_for_given_session(repository: Repository) -> None:
    _, resume, requirements = await _rated_resume(repository)
    await repository.save_ratings(resume.id, _drafts(requirements, 2))
    other_id, other_resume, other_requirements = await _rated_resume(repository)
    await repository.save_ratings(other_resume.id, _drafts(other_requirements[:1], 2))

    ratings = await repository.list_ratings(other_id)

    assert [(r.resume_id, r.requirement_id) for r in ratings] == [(other_resume.id, other_requirements[0].id)]


async def test_failed_save_ratings_rolls_back_and_keeps_the_previous_ratings(repository: Repository) -> None:
    session_id, resume, requirements = await _rated_resume(repository)
    original = _drafts(requirements, 2)
    await repository.save_ratings(resume.id, original)
    missing_requirement = max(r.id for r in requirements) + 1000

    with pytest.raises(aiosqlite.IntegrityError):
        await repository.save_ratings(resume.id, [RatingDraftFactory.build(requirement_id=missing_requirement)])
    await repository.touch_session(session_id)  # another method must not commit the half-done delete

    ratings = await repository.list_ratings(session_id)
    assert [Rating(resume_id=resume.id, **d.model_dump()) for d in original] == ratings


async def test_concurrent_set_vacancy_and_add_requirement_complete_and_stay_consistent(
    repository: Repository,
) -> None:
    session = await repository.create_session()

    await asyncio.wait_for(
        asyncio.gather(
            repository.set_vacancy(session.id, "new vacancy"),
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
    await repository.save_ratings(resume.id, _drafts(requirements, 2))
    await repository.save_ratings(other_resume.id, _drafts(other_requirements, 1))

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
    await repository.save_ratings(resume.id, _drafts(requirements, 2))
    await repository.set_resume_status(resume.id, ResumeStatus.DONE, model="m")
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
