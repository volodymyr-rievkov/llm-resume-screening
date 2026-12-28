import asyncio
from datetime import timedelta

import pytest

from llm_resume_screening.domain.models import (
    Category,
    Rating,
    Requirement,
    RequirementSource,
    Resume,
    ResumeStatus,
    Session,
)
from llm_resume_screening.domain.rules import CATEGORY_LIMITS
from llm_resume_screening.storage.repository import (
    NewRequirement,
    Repository,
    ResultsInputs,
    rating_from_row,
    requirement_from_row,
    resume_from_row,
    session_from_row,
)
from tests.shared.factories.domain import (
    FIXED_TIME,
    NewRequirementFactory,
    NewResumeFactory,
    RatingDraftFactory,
    RatingFactory,
    RequirementFactory,
    ResumeFactory,
    SessionFactory,
)
from tests.unit.mocks import make_connection, row_of


@pytest.mark.parametrize("vacancy_text", ["vacancy", None])
def test_session_from_row_round_trips(vacancy_text: str | None) -> None:
    session = SessionFactory.build(vacancy_text=vacancy_text)

    assert session_from_row(row_of(session)) == session


@pytest.mark.parametrize("quote_confirmed", [True, False, None])
@pytest.mark.parametrize("included", [True, False])
def test_requirement_from_row_round_trips(quote_confirmed: bool | None, included: bool) -> None:
    requirement = RequirementFactory.build(quote_confirmed=quote_confirmed, included=included)

    assert requirement_from_row(row_of(requirement)) == requirement


async def test_create_session_inserts_new_session_with_now_and_commits(repository: Repository, conn) -> None:
    session = await repository.create_session()

    assert session == Session(
        id=session.id,
        created_at=FIXED_TIME,
        last_activity_at=FIXED_TIME,
        vacancy_name=None,
        vacancy_text=None,
    )
    assert len(session.id) == 32
    conn.execute.assert_called_once()
    assert session.id in conn.execute.call_args.args[1]
    conn.commit.assert_awaited_once()


async def test_get_session_returns_session_or_none() -> None:
    session = SessionFactory.build()
    found = Repository(make_connection([row_of(session)]), lambda: FIXED_TIME)
    missing = Repository(make_connection([]), lambda: FIXED_TIME)

    assert await found.get_session(session.id) == session
    assert await missing.get_session(session.id) is None


async def test_touch_session_sets_last_activity_to_now(repository: Repository, conn) -> None:
    await repository.touch_session("s1")

    assert conn.execute.call_args.args[1] == (FIXED_TIME.isoformat(timespec="microseconds"), "s1")
    conn.commit.assert_awaited_once()


async def test_delete_session_commits(repository: Repository, conn) -> None:
    await repository.delete_session("s1")

    assert conn.execute.call_args.args[1] == ("s1",)
    conn.commit.assert_awaited_once()


async def test_delete_expired_sessions_uses_cutoff_and_returns_count() -> None:
    conn = make_connection(rowcount=3)
    repository = Repository(conn, lambda: FIXED_TIME)

    count = await repository.delete_expired_sessions(timedelta(hours=2))

    assert count == 3
    cutoff = (FIXED_TIME - timedelta(hours=2)).isoformat(timespec="microseconds")
    assert conn.execute.call_args.args[1] == (cutoff,)
    conn.commit.assert_awaited_once()


async def test_set_vacancy_updates_session_deletes_requirements_and_resets_resumes_in_one_commit(
    repository: Repository, conn
) -> None:
    await repository.set_vacancy("s1", "title", "vacancy text")

    statements = [call.args[0] for call in conn.execute.call_args_list]
    assert [sql.split()[0:3] for sql in statements] == [
        ["UPDATE", "sessions", "SET"],
        ["DELETE", "FROM", "requirements"],
        ["UPDATE", "resumes", "SET"],
    ]
    assert conn.execute.call_args_list[0].args[1] == ("title", "vacancy text", "s1")
    assert conn.execute.call_args_list[2].args[1] == (ResumeStatus.PENDING.value, "s1")
    conn.commit.assert_awaited_once()


async def test_add_requirement_returns_inserted_row_and_commits() -> None:
    requirement = RequirementFactory.build()
    conn = make_connection([row_of(requirement)])
    repository = Repository(conn, lambda: FIXED_TIME)
    item = NewRequirementFactory.build()

    result = await repository.add_requirement(requirement.session_id, item)

    assert result == requirement
    conn.commit.assert_awaited_once()


async def test_replace_requirements_deletes_old_inserts_each_and_commits_once() -> None:
    requirement = RequirementFactory.build()
    conn = make_connection([row_of(requirement)])
    repository = Repository(conn, lambda: FIXED_TIME)
    items: list[NewRequirement] = NewRequirementFactory.batch(2)

    result = await repository.replace_requirements(requirement.session_id, items)

    assert result == [requirement]  # read back after the included refresh
    assert conn.execute.call_count == 8  # delete, reset, 2 inserts, 3 included refreshes, read
    conn.commit.assert_awaited_once()


async def test_replace_requirements_with_no_items_resets_resumes() -> None:
    conn = make_connection()
    repository = Repository(conn, lambda: FIXED_TIME)

    assert await repository.replace_requirements("s1", []) == []
    statements = [call.args[0] for call in conn.execute.call_args_list]
    assert [sql.split()[0:3] for sql in statements] == [
        ["DELETE", "FROM", "requirements"],
        ["UPDATE", "resumes", "SET"],
        *[["UPDATE", "requirements", "SET"]] * len(CATEGORY_LIMITS),
        ["SELECT", "*", "FROM"],
    ]
    assert "error = NULL" in statements[1]
    assert "model = NULL" in statements[1]
    conn.commit.assert_awaited_once()


async def test_clear_ratings_deletes_the_ratings_and_resets_the_resumes_in_one_commit() -> None:
    conn = make_connection()
    repository = Repository(conn, lambda: FIXED_TIME)

    await repository.clear_ratings("s1")

    delete, reset = [call.args for call in conn.execute.call_args_list]
    assert delete[0].split()[0:3] == ["DELETE", "FROM", "ratings"]
    assert reset[0].split()[0:3] == ["UPDATE", "resumes", "SET"]
    assert "model = NULL" in reset[0]
    assert (delete[1], reset[1]) == (("s1",), (ResumeStatus.PENDING.value, "s1"))
    conn.commit.assert_awaited_once()


async def test_get_requirement_returns_requirement_or_none() -> None:
    requirement = RequirementFactory.build()
    found = Repository(make_connection([row_of(requirement)]), lambda: FIXED_TIME)
    missing = Repository(make_connection([]), lambda: FIXED_TIME)

    assert await found.get_requirement(requirement.session_id, requirement.id) == requirement
    assert await missing.get_requirement(requirement.session_id, requirement.id) is None


async def test_list_requirements_maps_rows() -> None:
    requirements: list[Requirement] = RequirementFactory.batch(2)
    repository = Repository(make_connection([row_of(r) for r in requirements]), lambda: FIXED_TIME)

    assert await repository.list_requirements("s1") == requirements


async def test_update_requirement_text_deletes_ratings_then_writes_the_manual_text(
    repository: Repository, conn
) -> None:
    await repository.update_requirement_text("s1", 7, "New")

    calls = conn.execute.call_args_list
    assert [c.args[0].split()[0:3] for c in calls[:2]] == [
        ["DELETE", "FROM", "ratings"],
        ["UPDATE", "requirements", "SET"],
    ]
    assert calls[1].args[1] == ("New", RequirementSource.MANUAL.value, 7, "s1")
    conn.commit.assert_awaited_once()


async def test_reorder_requirements_writes_category_and_position_of_each(repository: Repository, conn) -> None:
    await repository.reorder_requirements("s1", [(Category.CRITICAL, 5), (Category.NICE_TO_HAVE, 2)])

    assert [c.args[1] for c in conn.execute.call_args_list[:2]] == [
        (Category.CRITICAL.value, 1, 5, "s1"),
        (Category.NICE_TO_HAVE.value, 2, 2, "s1"),
    ]
    conn.commit.assert_awaited_once()


async def test_list_unrated_requirement_ids_collects_the_ids() -> None:
    repository = Repository(make_connection([{"id": 3}, {"id": 9}]), lambda: FIXED_TIME)

    assert await repository.list_unrated_requirement_ids("s1") == {3, 9}


async def test_delete_requirement_commits(repository: Repository, conn) -> None:
    await repository.delete_requirement("s1", 7)

    assert conn.execute.call_args_list[0].args[1] == (7, "s1")
    conn.commit.assert_awaited_once()


@pytest.mark.parametrize("status", list(ResumeStatus))
def test_resume_from_row_round_trips(status: ResumeStatus) -> None:
    resume = ResumeFactory.build(status=status)

    assert resume_from_row(row_of(resume)) == resume


@pytest.mark.parametrize("evidence_confirmed", [True, False])
def test_rating_from_row_round_trips(evidence_confirmed: bool) -> None:
    rating = RatingFactory.build(rating=1, evidence_confirmed=evidence_confirmed)

    assert rating_from_row(row_of(rating)) == rating


async def test_add_resume_returns_inserted_row_and_commits() -> None:
    resume = ResumeFactory.build()
    conn = make_connection([row_of(resume)])
    repository = Repository(conn, lambda: FIXED_TIME)

    result = await repository.add_resume(resume.session_id, NewResumeFactory.build())

    assert result == resume
    assert FIXED_TIME.isoformat(timespec="microseconds") in conn.execute.call_args.args[1]
    conn.commit.assert_awaited_once()


async def test_resume_lookups_return_resume_or_none() -> None:
    resume = ResumeFactory.build()
    found = Repository(make_connection([row_of(resume)]), lambda: FIXED_TIME)
    missing = Repository(make_connection([]), lambda: FIXED_TIME)

    assert await found.get_resume(resume.session_id, resume.id) == resume
    assert await missing.get_resume(resume.session_id, resume.id) is None
    assert await found.find_resume_by_hash(resume.session_id, resume.text_hash) == resume
    assert await missing.find_resume_by_hash(resume.session_id, resume.text_hash) is None


async def test_list_resumes_maps_rows() -> None:
    resumes: list[Resume] = ResumeFactory.batch(2)
    repository = Repository(make_connection([row_of(r) for r in resumes]), lambda: FIXED_TIME)

    assert await repository.list_resumes("s1") == resumes


async def test_count_resumes_returns_count() -> None:
    repository = Repository(make_connection([{"count": 4}]), lambda: FIXED_TIME)

    assert await repository.count_resumes("s1") == 4


@pytest.mark.parametrize(("rowcount", "deleted"), [(1, True), (0, False)])
async def test_delete_resume_reports_whether_a_row_was_deleted(rowcount: int, deleted: bool) -> None:
    conn = make_connection(rowcount=rowcount)

    result = await Repository(conn, lambda: FIXED_TIME).delete_resume("s1", 5)

    assert result is deleted
    assert conn.execute.call_args.args[1] == (5, "s1", ResumeStatus.PROCESSING.value)
    assert "status != ?" in conn.execute.call_args.args[0]
    conn.commit.assert_awaited_once()


async def test_set_resume_status_writes_status_and_error_only(repository: Repository, conn) -> None:
    await repository.set_resume_status(5, ResumeStatus.FAILED, error="boom")

    query, params = conn.execute.call_args.args
    assert params == (ResumeStatus.FAILED.value, "boom", 5)
    assert "model" not in query
    conn.commit.assert_awaited_once()


async def test_set_resume_status_without_error_passes_none(repository: Repository, conn) -> None:
    await repository.set_resume_status(5, ResumeStatus.PENDING)

    assert conn.execute.call_args.args[1] == (ResumeStatus.PENDING.value, None, 5)
    conn.commit.assert_awaited_once()


async def test_requeue_failed_returns_count_and_commits_once() -> None:
    conn = make_connection(rowcount=2)

    assert await Repository(conn, lambda: FIXED_TIME).requeue_failed("s1") == 2
    assert conn.execute.call_args.args[1] == (ResumeStatus.PENDING.value, "s1", ResumeStatus.FAILED.value)
    conn.commit.assert_awaited_once()


async def test_list_rated_requirement_ids_returns_the_ids_of_the_resume() -> None:
    conn = make_connection([{"requirement_id": 3}, {"requirement_id": 4}])

    assert await Repository(conn, lambda: FIXED_TIME).list_rated_requirement_ids(9) == {3, 4}
    assert conn.execute.call_args.args[1] == (9,)
    conn.commit.assert_awaited_once()


async def test_claim_next_pending_returns_claimed_resume_or_none() -> None:
    resume = ResumeFactory.build(status=ResumeStatus.PROCESSING)
    claimed_conn = make_connection([row_of(resume)])
    claimed = Repository(claimed_conn, lambda: FIXED_TIME)
    empty = Repository(make_connection([]), lambda: FIXED_TIME)

    assert await claimed.claim_next_pending(resume.session_id) == resume
    claimed_conn.commit.assert_awaited_once()
    assert await empty.claim_next_pending(resume.session_id) is None


@pytest.mark.parametrize(("session_id", "scoped"), [(None, False), ("s1", True)], ids=["all_sessions", "one_session"])
async def test_reset_processing_returns_count(session_id: str | None, scoped: bool) -> None:
    conn = make_connection(rowcount=2)
    repository = Repository(conn, lambda: FIXED_TIME)

    assert await repository.reset_processing(session_id) == 2
    conn.commit.assert_awaited_once()
    query, params = conn.execute.call_args.args
    assert ("session_id = ?" in query) is scoped
    assert params == (ResumeStatus.PENDING.value, ResumeStatus.PROCESSING.value, *([session_id] if scoped else []))


async def test_save_ratings_upserts_each_draft_and_writes_the_model_in_one_commit(repository: Repository, conn) -> None:
    drafts = RatingDraftFactory.batch(2, rating=2)

    await repository.save_ratings(9, drafts, "m")

    assert conn.execute.call_args.args[1] == ("m", 9)
    conn.execute.assert_called_once()
    rows = conn.executemany.await_args.args[1]
    assert [row[:2] for row in rows] == [(9, d.requirement_id) for d in drafts]
    assert rows[0][2:] == (drafts[0].rating, drafts[0].explanation, drafts[0].quote, int(drafts[0].evidence_confirmed))
    conn.commit.assert_awaited_once()


async def test_list_ratings_maps_rows() -> None:
    ratings: list[Rating] = RatingFactory.batch(2)
    repository = Repository(make_connection([row_of(r) for r in ratings]), lambda: FIXED_TIME)

    assert await repository.list_ratings("s1") == ratings


async def test_read_results_inputs_reads_all_three_in_one_transaction() -> None:
    resumes, requirements, ratings = ResumeFactory.batch(2), RequirementFactory.batch(2), RatingFactory.batch(2)
    conn = make_connection()
    conn.cursor.fetchall.side_effect = [
        [row_of(m) for m in resumes],
        [row_of(m) for m in requirements],
        [row_of(m) for m in ratings],
    ]

    inputs = await Repository(conn, lambda: FIXED_TIME).read_results_inputs("s1")

    assert inputs == ResultsInputs(resumes=resumes, requirements=requirements, ratings=ratings)
    assert conn.execute.call_count == 3
    conn.commit.assert_awaited_once()


READ_CASES = [
    pytest.param(lambda r: r.get_session("s"), [], id="get_session"),
    pytest.param(lambda r: r.get_requirement("s", 1), [], id="get_requirement"),
    pytest.param(lambda r: r.list_requirements("s"), [], id="list_requirements"),
    pytest.param(lambda r: r.get_resume("s", 1), [], id="get_resume"),
    pytest.param(lambda r: r.find_resume_by_hash("s", "h"), [], id="find_resume_by_hash"),
    pytest.param(lambda r: r.list_resumes("s"), [], id="list_resumes"),
    pytest.param(lambda r: r.count_resumes("s"), [{"count": 0}], id="count_resumes"),
    pytest.param(lambda r: r.list_ratings("s"), [], id="list_ratings"),
    pytest.param(lambda r: r.list_rated_requirement_ids(1), [], id="list_rated_requirement_ids"),
    pytest.param(lambda r: r.list_unrated_requirement_ids("s"), [], id="list_unrated_requirement_ids"),
    pytest.param(lambda r: r.read_results_inputs("s"), [], id="read_results_inputs"),
]
WRITE_CASES = [
    pytest.param(lambda r: r.create_session(), id="create_session"),
    pytest.param(lambda r: r.touch_session("s"), id="touch_session"),
    pytest.param(lambda r: r.delete_session("s"), id="delete_session"),
    pytest.param(lambda r: r.delete_expired_sessions(timedelta(hours=1)), id="delete_expired_sessions"),
    pytest.param(lambda r: r.set_vacancy("s", "name", "text"), id="set_vacancy"),
    pytest.param(lambda r: r.set_vacancy_name("s", "name"), id="set_vacancy_name"),
    pytest.param(lambda r: r.replace_requirements("s", [NewRequirementFactory.build()]), id="replace_requirements"),
    pytest.param(lambda r: r.add_requirement("s", NewRequirementFactory.build()), id="add_requirement"),
    pytest.param(lambda r: r.update_requirement_text("s", 1, "t"), id="update_requirement_text"),
    pytest.param(lambda r: r.reorder_requirements("s", [(Category.CRITICAL, 1)]), id="reorder_requirements"),
    pytest.param(lambda r: r.delete_requirement("s", 1), id="delete_requirement"),
    pytest.param(lambda r: r.add_resume("s", NewResumeFactory.build()), id="add_resume"),
    pytest.param(lambda r: r.delete_resume("s", 1), id="delete_resume"),
    pytest.param(lambda r: r.set_resume_status(1, ResumeStatus.DONE), id="set_resume_status"),
    pytest.param(lambda r: r.claim_next_pending("s"), id="claim_next_pending"),
    pytest.param(lambda r: r.reset_processing(), id="reset_processing"),
    pytest.param(lambda r: r.requeue_failed("s"), id="requeue_failed"),
    pytest.param(lambda r: r.clear_ratings("s"), id="clear_ratings"),
    pytest.param(lambda r: r.save_ratings(1, RatingDraftFactory.batch(1), "m"), id="save_ratings"),
]
LOCK_WAIT = 1  # seconds; a broken lock fails a test instead of hanging it


@pytest.mark.parametrize(("call", "rows"), READ_CASES)
async def test_read_methods_commit_once_inside_the_transaction(call, rows) -> None:
    conn = make_connection(rows)

    await call(Repository(conn, lambda: FIXED_TIME))

    conn.commit.assert_awaited_once()
    conn.rollback.assert_not_called()


@pytest.mark.parametrize("call", [pytest.param(c.values[0], id=c.id) for c in [*WRITE_CASES, *READ_CASES]])
async def test_failing_method_rolls_back_without_commit_and_reraises(call) -> None:
    conn = make_connection()
    conn.execute.side_effect = RuntimeError("boom")
    conn.executemany.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        await call(Repository(conn, lambda: FIXED_TIME))

    conn.rollback.assert_awaited_once()
    conn.commit.assert_not_called()


REFRESHING_EDITS = [
    pytest.param(lambda r: r.add_requirement("s", NewRequirementFactory.build()), id="add_requirement"),
    pytest.param(lambda r: r.update_requirement_text("s", 1, "t"), id="update_requirement_text"),
    pytest.param(lambda r: r.reorder_requirements("s", [(Category.CRITICAL, 1)]), id="reorder_requirements"),
    pytest.param(lambda r: r.delete_requirement("s", 1), id="delete_requirement"),
]


@pytest.mark.parametrize("call", REFRESHING_EDITS)
async def test_failing_status_refresh_rolls_the_edit_back(call) -> None:
    conn = make_connection([row_of(RequirementFactory.build())])
    cursor_context = conn.execute.return_value

    def execute(sql: str, _params: object = ()) -> object:
        if sql.startswith("UPDATE resumes"):
            raise RuntimeError("boom")
        return cursor_context

    conn.execute.side_effect = execute

    with pytest.raises(RuntimeError, match="boom"):
        await call(Repository(conn, lambda: FIXED_TIME))

    conn.rollback.assert_awaited_once()
    conn.commit.assert_not_called()


async def test_lock_is_released_after_a_failed_method(conn) -> None:
    repository = Repository(conn, lambda: FIXED_TIME)
    conn.execute.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        await repository.touch_session("s")
    conn.execute.side_effect = None

    await asyncio.wait_for(repository.touch_session("s"), timeout=LOCK_WAIT)

    conn.commit.assert_awaited_once()


async def test_second_method_starts_only_after_the_first_commits(conn, repository: Repository) -> None:
    log: list[str] = []
    first_commit_started, release = asyncio.Event(), asyncio.Event()
    original_execute = conn.execute.return_value

    def execute(sql: str, _params: object = ()) -> object:
        log.append(sql.split(maxsplit=1)[0])
        return original_execute

    async def commit() -> None:
        log.append("COMMIT")
        first_commit_started.set()
        await asyncio.wait_for(release.wait(), timeout=LOCK_WAIT)

    conn.execute.side_effect = execute
    conn.commit.side_effect = commit

    first = asyncio.create_task(repository.touch_session("s"))
    second = asyncio.create_task(repository.delete_session("s"))
    await asyncio.wait_for(first_commit_started.wait(), timeout=LOCK_WAIT)
    await asyncio.sleep(0)  # give the second method every chance to run its statement early
    assert log == ["UPDATE", "COMMIT"]
    release.set()
    await asyncio.wait_for(asyncio.gather(first, second), timeout=LOCK_WAIT)

    assert log == ["UPDATE", "COMMIT", "DELETE", "COMMIT"]


async def test_set_vacancy_name_updates_only_the_name_in_one_commit(repository: Repository, conn) -> None:
    await repository.set_vacancy_name("s1", "title")

    conn.execute.assert_called_once()
    assert conn.execute.call_args.args == ("UPDATE sessions SET vacancy_name = ? WHERE id = ?", ("title", "s1"))
    conn.commit.assert_awaited_once()
