"""SQLite repository over domain models; see docs/specs/resume-screening-prototype/SPEC.md section 9.2."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import aiosqlite

from llm_resume_screening.domain.models import (
    Category,
    FrozenModel,
    Rating,
    RatingDraft,
    Requirement,
    RequirementSource,
    Resume,
    ResumeStatus,
    Session,
)
from llm_resume_screening.domain.rules import CATEGORY_LIMITS

Row = Any  # sqlite3.Row, read by column name


# A resume is complete: its session has an included requirement and the resume is rated on each of them.
_COMPLETE = (
    "(EXISTS (SELECT 1 FROM requirements q WHERE q.session_id = resumes.session_id AND q.included = 1) "
    "AND NOT EXISTS (SELECT 1 FROM requirements q WHERE q.session_id = resumes.session_id AND q.included = 1 "
    "AND NOT EXISTS (SELECT 1 FROM ratings t WHERE t.resume_id = resumes.id AND t.requirement_id = q.id)))"
)


class NewRequirement(FrozenModel):
    category: Category
    text: str
    quote: str | None
    quote_confirmed: bool | None
    source: RequirementSource


class NewResume(FrozenModel):
    filename: str
    text: str
    text_hash: str
    status: ResumeStatus
    error: str | None
    model: str | None
    shortened: bool


class ResultsInputs(FrozenModel):
    resumes: list[Resume]
    requirements: list[Requirement]
    ratings: list[Rating]


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _optional_flag(value: int | None) -> int | None:
    return None if value is None else int(value)


def session_from_row(row: Row) -> Session:
    return Session(
        id=row["id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        last_activity_at=datetime.fromisoformat(row["last_activity_at"]),
        vacancy_name=row["vacancy_name"],
        vacancy_text=row["vacancy_text"],
    )


def requirement_from_row(row: Row) -> Requirement:
    quote_confirmed = row["quote_confirmed"]
    return Requirement(
        id=row["id"],
        session_id=row["session_id"],
        position=row["position"],
        category=Category(row["category"]),
        text=row["text"],
        quote=row["quote"],
        quote_confirmed=None if quote_confirmed is None else bool(quote_confirmed),
        source=RequirementSource(row["source"]),
        included=bool(row["included"]),
    )


def resume_from_row(row: Row) -> Resume:
    return Resume(
        id=row["id"],
        session_id=row["session_id"],
        position=row["position"],
        filename=row["filename"],
        text=row["text"],
        text_hash=row["text_hash"],
        status=ResumeStatus(row["status"]),
        error=row["error"],
        model=row["model"],
        shortened=bool(row["shortened"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def rating_from_row(row: Row) -> Rating:
    return Rating(
        resume_id=row["resume_id"],
        requirement_id=row["requirement_id"],
        rating=row["rating"],
        explanation=row["explanation"],
        quote=row["quote"],
        evidence_confirmed=bool(row["evidence_confirmed"]),
    )


class Repository:
    def __init__(self, conn: aiosqlite.Connection, now: Callable[[], datetime]) -> None:
        self._conn = conn
        self._now = now
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[None]:
        async with self._lock:
            try:
                yield
                await self._conn.commit()
            except BaseException:
                await self._conn.rollback()
                raise

    async def _query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        async with self._conn.execute(sql, params) as cursor:
            return list(await cursor.fetchall())

    async def _execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        async with self._conn.execute(sql, params) as cursor:
            return cursor.rowcount

    async def create_session(self) -> Session:
        async with self._transaction():
            now = self._now()
            session = Session(
                id=uuid.uuid4().hex,
                created_at=now,
                last_activity_at=now,
                vacancy_name=None,
                vacancy_text=None,
            )
            await self._execute(
                "INSERT INTO sessions (id, created_at, last_activity_at) VALUES (?, ?, ?)",
                (session.id, _iso(now), _iso(now)),
            )
            return session

    async def get_session(self, session_id: str) -> Session | None:
        async with self._transaction():
            rows = await self._query("SELECT * FROM sessions WHERE id = ?", (session_id,))
            return session_from_row(rows[0]) if rows else None

    async def touch_session(self, session_id: str) -> None:
        async with self._transaction():
            await self._execute(
                "UPDATE sessions SET last_activity_at = ? WHERE id = ?", (_iso(self._now()), session_id)
            )

    async def delete_session(self, session_id: str) -> None:
        async with self._transaction():
            await self._execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    async def delete_expired_sessions(self, ttl: timedelta) -> int:
        async with self._transaction():
            return await self._execute("DELETE FROM sessions WHERE last_activity_at < ?", (_iso(self._now() - ttl),))

    async def set_vacancy(self, session_id: str, name: str, text: str) -> None:
        async with self._transaction():
            await self._execute(
                "UPDATE sessions SET vacancy_name = ?, vacancy_text = ? WHERE id = ?", (name, text, session_id)
            )
            await self._execute("DELETE FROM requirements WHERE session_id = ?", (session_id,))
            await self._reset_resumes(session_id)

    async def set_vacancy_name(self, session_id: str, name: str) -> None:
        async with self._transaction():
            await self._execute("UPDATE sessions SET vacancy_name = ? WHERE id = ?", (name, session_id))

    async def _reset_resumes(self, session_id: str) -> None:
        await self._execute(
            "UPDATE resumes SET status = ?, error = NULL, model = NULL WHERE session_id = ?",
            (ResumeStatus.PENDING.value, session_id),
        )

    async def _refresh_resume_statuses(self, session_id: str) -> None:
        """Derive DONE/PENDING from the stored ratings; PROCESSING is never touched."""
        await self._execute(
            f"UPDATE resumes SET status = ?, error = NULL WHERE session_id = ? AND status IN (?, ?) AND {_COMPLETE}",  # noqa: S608 (constant only)
            (ResumeStatus.DONE.value, session_id, ResumeStatus.PENDING.value, ResumeStatus.FAILED.value),
        )
        await self._execute(
            f"UPDATE resumes SET status = ? WHERE session_id = ? AND status = ? AND NOT {_COMPLETE}",  # noqa: S608 (constant only)
            (ResumeStatus.PENDING.value, session_id, ResumeStatus.DONE.value),
        )

    async def _refresh_included(self, session_id: str) -> None:
        """The first requirements of each category up to its limit are included."""
        for category, limit in CATEGORY_LIMITS.items():
            await self._execute(
                "UPDATE requirements SET included = (SELECT COUNT(*) FROM requirements q "
                "WHERE q.session_id = requirements.session_id AND q.category = requirements.category "
                "AND q.position <= requirements.position) <= ? WHERE session_id = ? AND category = ?",
                (limit, session_id, category.value),
            )

    async def _insert_requirement(self, session_id: str, item: NewRequirement) -> int:
        """Store last in the session; `included` is set by `_refresh_included`."""
        rows = await self._query(
            "INSERT INTO requirements (session_id, position, category, text, quote, quote_confirmed, source, included) "
            "SELECT ?, COALESCE(MAX(position), 0) + 1, ?, ?, ?, ?, ?, 0 FROM requirements WHERE session_id = ? "
            "RETURNING id",
            (
                session_id,
                item.category.value,
                item.text,
                item.quote,
                _optional_flag(item.quote_confirmed),
                item.source.value,
                session_id,
            ),
        )
        return int(rows[0]["id"])

    async def replace_requirements(self, session_id: str, items: Sequence[NewRequirement]) -> list[Requirement]:
        async with self._transaction():
            await self._execute("DELETE FROM requirements WHERE session_id = ?", (session_id,))
            await self._reset_resumes(session_id)
            for item in items:
                await self._insert_requirement(session_id, item)
            await self._refresh_included(session_id)
            return await self._list_requirements(session_id)

    async def add_requirement(self, session_id: str, item: NewRequirement) -> Requirement:
        async with self._transaction():
            requirement_id = await self._insert_requirement(session_id, item)
            await self._refresh_included(session_id)
            await self._refresh_resume_statuses(session_id)
            added = await self._get_requirement(session_id, requirement_id)
            assert added is not None  # noqa: S101 - inserted in this transaction
            return added

    async def get_requirement(self, session_id: str, requirement_id: int) -> Requirement | None:
        async with self._transaction():
            return await self._get_requirement(session_id, requirement_id)

    async def _get_requirement(self, session_id: str, requirement_id: int) -> Requirement | None:
        rows = await self._query(
            "SELECT * FROM requirements WHERE id = ? AND session_id = ?", (requirement_id, session_id)
        )
        return requirement_from_row(rows[0]) if rows else None

    async def _list_requirements(self, session_id: str) -> list[Requirement]:
        rows = await self._query("SELECT * FROM requirements WHERE session_id = ? ORDER BY position", (session_id,))
        return [requirement_from_row(row) for row in rows]

    async def list_requirements(self, session_id: str) -> list[Requirement]:
        async with self._transaction():
            return await self._list_requirements(session_id)

    async def update_requirement_text(self, session_id: str, requirement_id: int, text: str) -> None:
        async with self._transaction():
            await self._execute(  # ratings of the old text are stale
                "DELETE FROM ratings WHERE requirement_id IN "
                "(SELECT id FROM requirements WHERE id = ? AND session_id = ?)",
                (requirement_id, session_id),
            )
            await self._execute(
                "UPDATE requirements SET text = ?, source = ? WHERE id = ? AND session_id = ?",
                (text, RequirementSource.MANUAL.value, requirement_id, session_id),
            )
            await self._refresh_resume_statuses(session_id)

    async def reorder_requirements(self, session_id: str, order: Sequence[tuple[Category, int]]) -> None:
        async with self._transaction():
            for position, (category, requirement_id) in enumerate(order, start=1):
                await self._execute(
                    "UPDATE requirements SET category = ?, position = ? WHERE id = ? AND session_id = ?",
                    (category.value, position, requirement_id, session_id),
                )
            await self._refresh_included(session_id)
            await self._refresh_resume_statuses(session_id)

    async def list_unrated_requirement_ids(self, session_id: str) -> set[int]:
        async with self._transaction():
            rows = await self._query(
                "SELECT q.id FROM requirements q WHERE q.session_id = ? AND EXISTS ("
                "SELECT 1 FROM resumes r WHERE r.session_id = q.session_id AND r.status = ? AND NOT EXISTS ("
                "SELECT 1 FROM ratings t WHERE t.resume_id = r.id AND t.requirement_id = q.id))",
                (session_id, ResumeStatus.DONE.value),
            )
            return {row["id"] for row in rows}

    async def delete_requirement(self, session_id: str, requirement_id: int) -> None:
        async with self._transaction():
            await self._execute(
                "DELETE FROM requirements WHERE id = ? AND session_id = ?", (requirement_id, session_id)
            )
            await self._refresh_included(session_id)
            await self._refresh_resume_statuses(session_id)

    async def add_resume(self, session_id: str, item: NewResume) -> Resume:
        async with self._transaction():
            rows = await self._query(
                "INSERT INTO resumes "
                "(session_id, position, filename, text, text_hash, status, error, model, shortened, created_at) "
                "SELECT ?, COALESCE(MAX(position), 0) + 1, ?, ?, ?, ?, ?, ?, ?, ? FROM resumes WHERE session_id = ? "
                "RETURNING *",
                (
                    session_id,
                    item.filename,
                    item.text,
                    item.text_hash,
                    item.status.value,
                    item.error,
                    item.model,
                    int(item.shortened),
                    _iso(self._now()),
                    session_id,
                ),
            )
            return resume_from_row(rows[0])

    async def get_resume(self, session_id: str, resume_id: int) -> Resume | None:
        async with self._transaction():
            rows = await self._query("SELECT * FROM resumes WHERE id = ? AND session_id = ?", (resume_id, session_id))
            return resume_from_row(rows[0]) if rows else None

    async def find_resume_by_hash(self, session_id: str, text_hash: str) -> Resume | None:
        async with self._transaction():
            rows = await self._query(
                "SELECT * FROM resumes WHERE session_id = ? AND text_hash = ?", (session_id, text_hash)
            )
            return resume_from_row(rows[0]) if rows else None

    async def _list_resumes(self, session_id: str) -> list[Resume]:
        rows = await self._query("SELECT * FROM resumes WHERE session_id = ? ORDER BY position", (session_id,))
        return [resume_from_row(row) for row in rows]

    async def list_resumes(self, session_id: str) -> list[Resume]:
        async with self._transaction():
            return await self._list_resumes(session_id)

    async def count_resumes(self, session_id: str) -> int:
        async with self._transaction():
            rows = await self._query("SELECT COUNT(*) AS count FROM resumes WHERE session_id = ?", (session_id,))
            return int(rows[0]["count"])

    async def delete_resume(self, session_id: str, resume_id: int) -> bool:
        async with self._transaction():
            deleted = await self._execute(
                "DELETE FROM resumes WHERE id = ? AND session_id = ? AND status != ?",
                (resume_id, session_id, ResumeStatus.PROCESSING.value),
            )
            return deleted > 0

    async def set_resume_status(self, resume_id: int, status: ResumeStatus, error: str | None = None) -> None:
        async with self._transaction():
            await self._execute(
                "UPDATE resumes SET status = ?, error = ? WHERE id = ?", (status.value, error, resume_id)
            )

    async def claim_next_pending(self, session_id: str) -> Resume | None:
        async with self._transaction():
            rows = await self._query(
                "UPDATE resumes SET status = ? WHERE id = ("
                "SELECT id FROM resumes WHERE session_id = ? AND status = ? ORDER BY position LIMIT 1) RETURNING *",
                (ResumeStatus.PROCESSING.value, session_id, ResumeStatus.PENDING.value),
            )
            return resume_from_row(rows[0]) if rows else None

    async def requeue_failed(self, session_id: str) -> int:
        async with self._transaction():
            return await self._execute(
                "UPDATE resumes SET status = ?, error = NULL WHERE session_id = ? AND status = ?",
                (ResumeStatus.PENDING.value, session_id, ResumeStatus.FAILED.value),
            )

    async def clear_ratings(self, session_id: str) -> None:
        async with self._transaction():
            await self._execute(
                "DELETE FROM ratings WHERE resume_id IN (SELECT id FROM resumes WHERE session_id = ?)", (session_id,)
            )
            await self._reset_resumes(session_id)

    async def list_rated_requirement_ids(self, resume_id: int) -> set[int]:
        async with self._transaction():
            rows = await self._query("SELECT requirement_id FROM ratings WHERE resume_id = ?", (resume_id,))
            return {int(row["requirement_id"]) for row in rows}

    async def reset_processing(self, session_id: str | None = None) -> int:
        query = "UPDATE resumes SET status = ? WHERE status = ?"
        params: tuple[str, ...] = (ResumeStatus.PENDING.value, ResumeStatus.PROCESSING.value)
        if session_id is not None:
            query += " AND session_id = ?"
            params += (session_id,)
        async with self._transaction():
            return await self._execute(query, params)

    async def save_ratings(self, resume_id: int, drafts: Sequence[RatingDraft], model: str) -> None:
        async with self._transaction():
            await self._conn.executemany(
                "INSERT INTO ratings (resume_id, requirement_id, rating, explanation, quote, evidence_confirmed) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(resume_id, requirement_id) DO UPDATE SET rating = excluded.rating, "
                "explanation = excluded.explanation, quote = excluded.quote, "
                "evidence_confirmed = excluded.evidence_confirmed",
                [
                    (resume_id, d.requirement_id, d.rating, d.explanation, d.quote, int(d.evidence_confirmed))
                    for d in drafts
                ],
            )
            await self._execute("UPDATE resumes SET model = ? WHERE id = ?", (model, resume_id))

    async def _list_ratings(self, session_id: str) -> list[Rating]:
        rows = await self._query(
            "SELECT ratings.* FROM ratings JOIN resumes ON resumes.id = ratings.resume_id "
            "WHERE resumes.session_id = ? ORDER BY ratings.resume_id, ratings.requirement_id",
            (session_id,),
        )
        return [rating_from_row(row) for row in rows]

    async def list_ratings(self, session_id: str) -> list[Rating]:
        async with self._transaction():
            return await self._list_ratings(session_id)

    async def read_results_inputs(self, session_id: str) -> ResultsInputs:
        async with self._transaction():
            return ResultsInputs(
                resumes=await self._list_resumes(session_id),
                requirements=await self._list_requirements(session_id),
                ratings=await self._list_ratings(session_id),
            )
