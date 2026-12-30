"""SQLite connection and schema; see docs/specs/resume-screening-prototype/SPEC.md section 9.1."""

import contextlib
from pathlib import Path

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    last_activity_at TEXT NOT NULL,
    vacancy_name TEXT,
    vacancy_text TEXT
);
CREATE TABLE IF NOT EXISTS requirements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    category TEXT NOT NULL,
    text TEXT NOT NULL,
    quote TEXT,
    quote_confirmed INTEGER,
    source TEXT NOT NULL,
    included INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS resumes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    filename TEXT NOT NULL,
    text TEXT NOT NULL,
    text_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    model TEXT,
    shortened INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(session_id, text_hash)
);
CREATE TABLE IF NOT EXISTS ratings (
    resume_id INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL,
    explanation TEXT NOT NULL,
    quote TEXT,
    evidence_confirmed INTEGER NOT NULL,
    PRIMARY KEY(resume_id, requirement_id)
);
"""


async def connect(path: Path) -> aiosqlite.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(path)
    try:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.execute("PRAGMA journal_mode = WAL")
        await conn.executescript(SCHEMA)
        await conn.commit()
    except BaseException:
        with contextlib.suppress(Exception):
            await conn.close()
        raise
    return conn
