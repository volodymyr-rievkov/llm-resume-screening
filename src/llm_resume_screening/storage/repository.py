"""SQLite repository over domain models; see specs/resume-screening-prototype/SPEC.md section 9.2."""

import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import aiosqlite

from llm_resume_screening.domain.models import (
    Category,
    FrozenModel,
    Requirement,
    RequirementSource,
    Session,
)

Row = Any  # sqlite3.Row, read by column name


class NewRequirement(FrozenModel):
    category: Category
    text: str
    quote: str | None
    quote_confirmed: bool | None
    source: RequirementSource
    included: bool


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _optional_flag(value: int | None) -> int | None:
    return None if value is None else int(value)


def session_from_row(row: Row) -> Session:
    return Session(
        id=row["id"],
        created_at=datetime.fromisoformat(row["created_at"]),
        last_activity_at=datetime.fromisoformat(row["last_activity_at"]),
        vacancy_text=row["vacancy_text"],
        requirements_approved=bool(row["requirements_approved"]),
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


class Repository:
    def __init__(self, conn: aiosqlite.Connection, now: Callable[[], datetime]) -> None:
        self._conn = conn
        self._now = now

    async def _query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        async with self._conn.execute(sql, params) as cursor:
            return list(await cursor.fetchall())

    async def _execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        async with self._conn.execute(sql, params) as cursor:
            return cursor.rowcount

    async def create_session(self) -> Session:
        now = self._now()
        session = Session(
            id=uuid.uuid4().hex, created_at=now, last_activity_at=now, vacancy_text=None, requirements_approved=False
        )
        await self._execute(
            "INSERT INTO sessions (id, created_at, last_activity_at) VALUES (?, ?, ?)",
            (session.id, _iso(now), _iso(now)),
        )
        await self._conn.commit()
        return session

    async def get_session(self, session_id: str) -> Session | None:
        rows = await self._query("SELECT * FROM sessions WHERE id = ?", (session_id,))
        return session_from_row(rows[0]) if rows else None

    async def touch_session(self, session_id: str) -> None:
        await self._execute("UPDATE sessions SET last_activity_at = ? WHERE id = ?", (_iso(self._now()), session_id))
        await self._conn.commit()

    async def delete_session(self, session_id: str) -> None:
        await self._execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await self._conn.commit()

    async def delete_expired_sessions(self, ttl: timedelta) -> int:
        count = await self._execute("DELETE FROM sessions WHERE last_activity_at < ?", (_iso(self._now() - ttl),))
        await self._conn.commit()
        return count

    async def set_vacancy(self, session_id: str, text: str) -> None:
        await self._execute(
            "UPDATE sessions SET vacancy_text = ?, requirements_approved = 0 WHERE id = ?", (text, session_id)
        )
        await self._execute("DELETE FROM requirements WHERE session_id = ?", (session_id,))
        await self._execute("DELETE FROM resumes WHERE session_id = ?", (session_id,))
        await self._conn.commit()

    async def set_requirements_approved(self, session_id: str, approved: bool) -> None:  # noqa: FBT001
        await self._execute("UPDATE sessions SET requirements_approved = ? WHERE id = ?", (int(approved), session_id))
        await self._conn.commit()

    async def _insert_requirement(self, session_id: str, item: NewRequirement) -> Requirement:
        rows = await self._query(
            "INSERT INTO requirements (session_id, position, category, text, quote, quote_confirmed, source, included) "
            "SELECT ?, COALESCE(MAX(position), 0) + 1, ?, ?, ?, ?, ?, ? FROM requirements WHERE session_id = ? "
            "RETURNING *",
            (
                session_id,
                item.category.value,
                item.text,
                item.quote,
                _optional_flag(item.quote_confirmed),
                item.source.value,
                int(item.included),
                session_id,
            ),
        )
        return requirement_from_row(rows[0])

    async def replace_requirements(self, session_id: str, items: Sequence[NewRequirement]) -> list[Requirement]:
        await self._execute("DELETE FROM requirements WHERE session_id = ?", (session_id,))
        requirements = [await self._insert_requirement(session_id, item) for item in items]
        await self._conn.commit()
        return requirements

    async def add_requirement(self, session_id: str, item: NewRequirement) -> Requirement:
        requirement = await self._insert_requirement(session_id, item)
        await self._conn.commit()
        return requirement

    async def get_requirement(self, session_id: str, requirement_id: int) -> Requirement | None:
        rows = await self._query(
            "SELECT * FROM requirements WHERE id = ? AND session_id = ?", (requirement_id, session_id)
        )
        return requirement_from_row(rows[0]) if rows else None

    async def list_requirements(self, session_id: str) -> list[Requirement]:
        rows = await self._query("SELECT * FROM requirements WHERE session_id = ? ORDER BY position", (session_id,))
        return [requirement_from_row(row) for row in rows]

    async def update_requirement(self, requirement: Requirement) -> Requirement:
        await self._execute(
            "UPDATE requirements SET position = ?, category = ?, text = ?, quote = ?, quote_confirmed = ?, "
            "source = ?, included = ? WHERE id = ? AND session_id = ?",
            (
                requirement.position,
                requirement.category.value,
                requirement.text,
                requirement.quote,
                _optional_flag(requirement.quote_confirmed),
                requirement.source.value,
                int(requirement.included),
                requirement.id,
                requirement.session_id,
            ),
        )
        await self._conn.commit()
        return requirement

    async def delete_requirement(self, session_id: str, requirement_id: int) -> None:
        await self._execute("DELETE FROM requirements WHERE id = ? AND session_id = ?", (requirement_id, session_id))
        await self._conn.commit()
