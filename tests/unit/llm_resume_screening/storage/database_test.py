from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import aiosqlite

from llm_resume_screening.storage.database import SCHEMA, connect


async def test_connect_prepares_directory_pragmas_and_schema(mocker):
    conn = AsyncMock()
    open_connection = mocker.patch.object(aiosqlite, "connect", AsyncMock(return_value=conn))
    path = MagicMock(spec=Path)

    result = await connect(path)

    path.parent.mkdir.assert_called_once_with(parents=True, exist_ok=True)
    open_connection.assert_awaited_once_with(path)
    assert result is conn
    assert conn.row_factory is aiosqlite.Row
    executed = [call.args[0] for call in conn.execute.await_args_list]
    assert executed == ["PRAGMA foreign_keys = ON", "PRAGMA journal_mode = WAL"]
    conn.executescript.assert_awaited_once_with(SCHEMA)
    conn.commit.assert_awaited_once()
