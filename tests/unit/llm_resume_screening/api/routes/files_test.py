import asyncio
import threading

import httpx
import pytest
from starlette.datastructures import UploadFile

from llm_resume_screening.api.routes import files as files_module
from tests.shared.constants import MAX_FILE_BYTES, MAX_TEXT_CHARS

PATH = "/api/files/text"


async def _post(http: httpx.AsyncClient, filename: str, data: bytes) -> httpx.Response:
    return await http.post(PATH, files={"file": (filename, data)})


async def test_returns_cleaned_text_and_counts(http, repo):
    response = await _post(http, "cv.txt", b"  Python   developer\r\nwith 5 years  ")

    assert response.status_code == 200
    text = "Python developer\nwith 5 years"
    assert response.json() == {"text": text, "char_count": len(text), "max_chars": MAX_TEXT_CHARS}
    assert repo.mock_calls == []


@pytest.mark.parametrize(
    ("filename", "data", "status", "code"),
    [
        ("cv.txt", b"x" * (MAX_FILE_BYTES + 1), 413, "file_too_large"),
        ("cv.exe", b"binary", 415, "unsupported_format"),
        ("cv.pdf", b"not a pdf at all", 422, "unreadable_file"),
        ("cv.txt", b"too short", 422, "text_too_short"),
        ("cv.txt", b" \n\t ", 422, "text_too_short"),
    ],
)
async def test_errors_map_to_status_and_code(http, filename, data, status, code):
    response = await _post(http, filename, data)

    assert response.status_code == status
    assert response.json()["detail"]["code"] == code


async def test_over_limit_text_is_returned_not_rejected(http, repo):
    response = await _post(http, "cv.txt", b"x" * (MAX_TEXT_CHARS + 10))

    assert response.status_code == 200
    body = response.json()
    assert body["char_count"] == MAX_TEXT_CHARS + 10 > body["max_chars"]
    assert repo.mock_calls == []


async def test_missing_file_keeps_default_validation_error(http):
    response = await http.post(PATH)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


async def test_upload_is_read_with_one_byte_over_the_limit(http, mocker):
    read = mocker.spy(UploadFile, "read")

    response = await _post(http, "cv.txt", b"x" * (MAX_FILE_BYTES + 10))

    assert response.status_code == 413
    read.assert_awaited_once_with(mocker.ANY, MAX_FILE_BYTES + 1)


async def test_extraction_runs_in_a_worker_thread(http, mocker):
    to_thread = mocker.spy(asyncio, "to_thread")
    threads: dict[str, int] = {}

    def record(name: str) -> None:
        original = getattr(files_module, name)

        def call(*args: object) -> object:
            threads[name] = threading.get_ident()
            return original(*args)

        mocker.patch.object(files_module, name, side_effect=call)

    record("extract_text")
    record("clean_text")

    response = await _post(http, "cv.txt", b"Python developer")

    assert response.status_code == 200
    to_thread.assert_awaited_once()
    assert threads["extract_text"] == threads["clean_text"] != threading.get_ident()


async def test_lone_surrogate_from_a_parser_is_replaced(http, mocker):
    mocker.patch.object(files_module, "extract_text", return_value="Python \ud800 developer")

    response = await _post(http, "cv.pdf", b"data")

    assert (response.status_code, response.json()["text"]) == (200, "Python \ufffd developer")


async def test_old_url_is_gone(http):
    response = await http.post("/api/extract", files={"file": ("cv.txt", b"Python developer")})

    assert response.status_code == 404
