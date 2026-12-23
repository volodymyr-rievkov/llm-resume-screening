import httpx
import pytest

from tests.shared.constants import MAX_FILE_BYTES, MAX_TEXT_CHARS

PATH = "/api/extract"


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
