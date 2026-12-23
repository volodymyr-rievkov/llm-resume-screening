import zipfile

import pytest
from pypdf.errors import PdfReadError
from pytest_mock import MockerFixture

from llm_resume_screening.text import extraction
from llm_resume_screening.text.extraction import (
    ExtractionError,
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
    extract_text,
)

MAX_BYTES = 100
CYRILLIC = "\u041f\u0440\u0438\u0432\u0456\u0442"


def test_error_codes() -> None:
    assert FileTooLargeError("m").code == "file_too_large"
    assert UnsupportedFormatError("m").code == "unsupported_format"
    assert UnreadableFileError("m").code == "unreadable_file"
    assert str(ExtractionError("boom")) == "boom"
    assert all(issubclass(c, ExtractionError) for c in (FileTooLargeError, UnsupportedFormatError, UnreadableFileError))


def test_size_check_runs_before_extension_check() -> None:
    with pytest.raises(FileTooLargeError):
        extract_text("resume.exe", b"x" * (MAX_BYTES + 1), MAX_BYTES)


def test_exactly_max_bytes_passes() -> None:
    assert extract_text("a.txt", b"x" * MAX_BYTES, MAX_BYTES) == "x" * MAX_BYTES


@pytest.mark.parametrize("filename", ["a.exe", "a.doc", "a.rtf", "noextension", ""])
def test_unsupported_extension(filename: str) -> None:
    with pytest.raises(UnsupportedFormatError) as info:
        extract_text(filename, b"data", MAX_BYTES)
    assert info.value.code == "unsupported_format"


def test_uppercase_extension_accepted(mocker: MockerFixture) -> None:
    page = mocker.Mock()
    page.extract_text.return_value = "hello"
    reader = mocker.Mock(is_encrypted=False, pages=[page])
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    assert extract_text("CV.PDF", b"data", MAX_BYTES) == "hello"


def test_txt_utf8_bom_stripped() -> None:
    assert extract_text("a.txt", f"\ufeff{CYRILLIC}".encode(), MAX_BYTES) == CYRILLIC


def test_txt_cp1251_fallback() -> None:
    assert extract_text("a.txt", CYRILLIC.encode("cp1251"), MAX_BYTES) == CYRILLIC


def test_txt_undecodable_is_unreadable() -> None:
    # 0x98 is undefined in cp1251 and invalid as UTF-8
    with pytest.raises(UnreadableFileError):
        extract_text("a.txt", b"\x98", MAX_BYTES)


def test_md_decoded() -> None:
    assert extract_text("a.md", b"# Title", MAX_BYTES) == "# Title"


def test_pdf_pages_joined_and_none_becomes_empty(mocker: MockerFixture) -> None:
    pages = [mocker.Mock(), mocker.Mock(), mocker.Mock()]
    pages[0].extract_text.return_value = "one"
    pages[1].extract_text.return_value = None
    pages[2].extract_text.return_value = "three"
    reader = mocker.Mock(is_encrypted=False, pages=pages)
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    assert extract_text("a.pdf", b"data", MAX_BYTES) == "one\n\nthree"


def test_pdf_encrypted_is_unreadable(mocker: MockerFixture) -> None:
    reader = mocker.Mock(is_encrypted=True, pages=[])
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    with pytest.raises(UnreadableFileError) as info:
        extract_text("a.pdf", b"data", MAX_BYTES)
    assert info.value.code == "unreadable_file"


def test_pdf_reader_error_is_unreadable(mocker: MockerFixture) -> None:
    mocker.patch.object(extraction, "PdfReader", side_effect=PdfReadError("bad"))
    with pytest.raises(UnreadableFileError):
        extract_text("a.pdf", b"data", MAX_BYTES)


def test_pdf_page_error_is_unreadable(mocker: MockerFixture) -> None:
    page = mocker.Mock()
    page.extract_text.side_effect = PdfReadError("bad page")
    reader = mocker.Mock(is_encrypted=False, pages=[page])
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    with pytest.raises(UnreadableFileError):
        extract_text("a.pdf", b"data", MAX_BYTES)


def test_docx_paragraphs_then_table_cells(mocker: MockerFixture) -> None:
    cells = [mocker.Mock(text="c1"), mocker.Mock(text="c2")]
    table = mocker.Mock()
    table.rows = [mocker.Mock(cells=cells)]
    document = mocker.Mock(paragraphs=[mocker.Mock(text="p1"), mocker.Mock(text="p2")], tables=[table])
    mocker.patch.object(extraction, "Document", return_value=document)
    assert extract_text("a.docx", b"data", MAX_BYTES) == "p1\np2\nc1\nc2"


@pytest.mark.parametrize("error", [zipfile.BadZipFile("x"), KeyError("x"), ValueError("x")])
def test_docx_errors_are_unreadable(mocker: MockerFixture, error: Exception) -> None:
    mocker.patch.object(extraction, "Document", side_effect=error)
    with pytest.raises(UnreadableFileError) as info:
        extract_text("a.docx", b"data", MAX_BYTES)
    assert info.value.code == "unreadable_file"


def test_pdf_unexpected_parser_error_is_unreadable(mocker: MockerFixture) -> None:
    page = mocker.Mock()
    page.extract_text.side_effect = RecursionError("deep")
    reader = mocker.Mock(is_encrypted=False, pages=[page])
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    with pytest.raises(UnreadableFileError) as info:
        extract_text("a.pdf", b"data", MAX_BYTES)
    assert info.value.code == "unreadable_file"


def test_pdf_constructor_unexpected_error_is_unreadable(mocker: MockerFixture) -> None:
    mocker.patch.object(extraction, "PdfReader", side_effect=AttributeError("x"))
    with pytest.raises(UnreadableFileError):
        extract_text("a.pdf", b"data", MAX_BYTES)


def test_docx_unexpected_parser_error_is_unreadable(mocker: MockerFixture) -> None:
    mocker.patch.object(extraction, "Document", side_effect=RuntimeError("bad xml"))
    with pytest.raises(UnreadableFileError):
        extract_text("a.docx", b"data", MAX_BYTES)
