"""Reusable unit-test mocks; unit-only (integration tests use real components)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from enum import StrEnum
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiosqlite
from pydantic import BaseModel
from pytest_mock import MockerFixture

from llm_resume_screening.domain.models import Session
from llm_resume_screening.services.evaluation_runner import EvaluationRunner
from llm_resume_screening.storage.repository import Repository


def make_connection(rows: list[dict[str, Any]] | None = None, rowcount: int = 0) -> MagicMock:
    """Fake `aiosqlite.Connection`; every `execute` yields one cursor (`conn.cursor`) with the given rows."""
    cursor = AsyncMock()
    cursor.fetchall.return_value = rows or []
    cursor.rowcount = rowcount
    context = MagicMock()
    context.__aenter__.return_value = cursor
    conn = MagicMock(spec=aiosqlite.Connection)
    conn.execute = MagicMock(return_value=context)  # a plain call yielding an async context manager
    conn.cursor = cursor
    return conn


def row_of(model: BaseModel) -> dict[str, Any]:
    """Database-shaped row of a domain model: bools as ints, datetimes as ISO strings, enums as values."""
    row: dict[str, Any] = {}
    for name, value in model.model_dump().items():
        if isinstance(value, bool):
            row[name] = int(value)
        elif isinstance(value, datetime):
            row[name] = value.isoformat()
        elif isinstance(value, StrEnum):
            row[name] = value.value
        else:
            row[name] = value
    return row


def make_repository(mocker: MockerFixture) -> Any:
    """Autospec `Repository` (async methods become `AsyncMock`); set `return_value`s per test."""
    return mocker.create_autospec(Repository, instance=True)


def make_runner(mocker: MockerFixture) -> Any:
    """Autospec `EvaluationRunner` (`start` stays sync, `cancel` and `wait` are `AsyncMock`)."""
    return mocker.create_autospec(EvaluationRunner, instance=True)


class FakeSessionLocks:
    """Stand-in for `SessionLocks`: `hold` yields `fresh` and records `held` (repo, id) and `events`."""

    def __init__(self) -> None:
        self.fresh: Session | None = None
        self.held: list[tuple[Any, str]] = []
        self.events: list[str] = []

    @asynccontextmanager
    async def hold(self, repo: Any, session_id: str) -> AsyncIterator[Session | None]:
        self.held.append((repo, session_id))
        self.events.append("enter")
        try:
            yield self.fresh
        finally:
            self.events.append("exit")
