import codecs
import dataclasses
import zipfile
from io import BytesIO

import pypdf
import pytest
from pypdf import PasswordType
from pypdf.errors import LimitReachedError, PdfReadError
from pytest_mock import MockerFixture

from llm_resume_screening.text import extraction
from llm_resume_screening.text.extraction import (
    ExtractionError,
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
    extract_text,
)
from tests.shared.factories.files import (
    STRUCTURED_DOCX_LINES,
    docx_bytes,
    structured_docx_bytes,
    zip_bytes,
)

MAX_BYTES = 100
CYRILLIC = "\u041f\u0440\u0438\u0432\u0456\u0442"
EMPTY_ZIP = zip_bytes({})  # passes the unpacked-size check, so the patched `Document` is reached
UNPACK_LIMIT = 1_000
DOCX_MAX_BYTES = 1_000_000  # a real DOCX is far larger than MAX_BYTES
PDF_TOO_LARGE = "The PDF file is too large when unpacked."
DOCX_TOO_LARGE = "The DOCX file is too large when unpacked."
UNDECODABLE = "The text file cannot be decoded."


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


@pytest.mark.parametrize("filename", ["a.txt", "a.md"])
@pytest.mark.parametrize(
    ("bom", "encoding"),
    [
        pytest.param(codecs.BOM_UTF16_LE, "utf-16-le", id="little-endian"),
        pytest.param(codecs.BOM_UTF16_BE, "utf-16-be", id="big-endian"),
    ],
)
def test_text_utf16_with_bom_is_decoded(filename: str, bom: bytes, encoding: str) -> None:
    assert extract_text(filename, bom + CYRILLIC.encode(encoding), MAX_BYTES) == CYRILLIC


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(f"{CYRILLIC} 5".encode("utf-16-le"), id="utf16-without-bom"),
        pytest.param(codecs.BOM_UTF32_LE + CYRILLIC.encode("utf-32-le"), id="utf32-le"),
        pytest.param(codecs.BOM_UTF32_BE + CYRILLIC.encode("utf-32-be"), id="utf32-be"),
        pytest.param(b"ab\x00cd", id="nul-byte"),
        pytest.param(codecs.BOM_UTF16_LE + b"a\x00b", id="truncated-utf16"),
    ],
)
def test_text_that_cannot_be_decoded_is_unreadable(data: bytes) -> None:
    with pytest.raises(UnreadableFileError, match=UNDECODABLE):
        extract_text("a.txt", data, MAX_BYTES)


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


def test_pdf_encrypted_that_the_empty_password_does_not_open_is_unreadable(mocker: MockerFixture) -> None:
    page = mocker.Mock()
    reader = mocker.Mock(is_encrypted=True, pages=[page])
    reader.decrypt.return_value = PasswordType.NOT_DECRYPTED
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    with pytest.raises(UnreadableFileError, match=r"The PDF file is encrypted\.") as info:
        extract_text("a.pdf", b"data", MAX_BYTES)
    assert info.value.code == "unreadable_file"
    page.extract_text.assert_not_called()


@pytest.mark.parametrize("password_type", [PasswordType.USER_PASSWORD, PasswordType.OWNER_PASSWORD])
def test_pdf_encrypted_that_the_empty_password_opens_is_read(
    mocker: MockerFixture, password_type: PasswordType
) -> None:
    page = mocker.Mock()
    page.extract_text.return_value = "hello"
    reader = mocker.Mock(is_encrypted=True, pages=[page])
    reader.decrypt.return_value = password_type
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    assert extract_text("a.pdf", b"data", MAX_BYTES) == "hello"
    reader.decrypt.assert_called_once_with("")


def test_pdf_that_is_not_encrypted_is_not_decrypted(mocker: MockerFixture) -> None:
    reader = mocker.Mock(is_encrypted=False, pages=[])
    mocker.patch.object(extraction, "PdfReader", return_value=reader)
    extract_text("a.pdf", b"data", MAX_BYTES)
    reader.decrypt.assert_not_called()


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


def test_docx_paragraphs_then_table_cells() -> None:
    data = docx_bytes(["p1", "p2"], ["c1", "c2"])
    assert extract_text("a.docx", data, DOCX_MAX_BYTES) == "p1\np2\nc1\nc2"


def test_docx_table_between_paragraphs_is_read_between_them() -> None:
    data = docx_bytes(["before"], ["c1", "c2"], closing=["after"])
    assert extract_text("a.docx", data, DOCX_MAX_BYTES) == "before\nc1\nc2\nafter"


def test_docx_tab_and_line_break_are_kept() -> None:
    data = docx_bytes(["a\tb\nc"], [])
    assert extract_text("a.docx", data, DOCX_MAX_BYTES) == "a\tb\nc"


def test_docx_repeated_copies_are_skipped_and_leave_an_empty_line() -> None:
    alternate, between, moved, closing = STRUCTURED_DOCX_LINES[-4:]
    text = extract_text("a.docx", structured_docx_bytes(), DOCX_MAX_BYTES)
    assert text.endswith(f"\n{alternate}\n\n{between}\n{moved}\n{closing}")


def test_docx_empty_document_gives_empty_text() -> None:
    assert extract_text("a.docx", docx_bytes([], []), DOCX_MAX_BYTES) == ""


@pytest.mark.parametrize("error", [zipfile.BadZipFile("x"), KeyError("x"), ValueError("x")])
def test_docx_errors_are_unreadable(mocker: MockerFixture, error: Exception) -> None:
    mocker.patch.object(extraction, "Document", side_effect=error)
    with pytest.raises(UnreadableFileError) as info:
        extract_text("a.docx", EMPTY_ZIP, MAX_BYTES)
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
        extract_text("a.docx", EMPTY_ZIP, MAX_BYTES)


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param({"a": b"x" * (UNPACK_LIMIT + 1)}, id="one-entry"),
        pytest.param({"a": b"x" * UNPACK_LIMIT, "b": b"x"}, id="sum-of-entries"),
    ],
)
def test_docx_unpacking_over_the_limit_is_too_large(mocker: MockerFixture, entries: dict[str, bytes]) -> None:
    document = mocker.patch.object(extraction, "Document")
    with pytest.raises(FileTooLargeError, match=DOCX_TOO_LARGE) as info:
        extract_text("a.docx", zip_bytes(entries), UNPACK_LIMIT)
    assert info.value.code == "file_too_large"
    document.assert_not_called()


def test_docx_unpacking_to_exactly_the_limit_is_parsed() -> None:
    data = docx_bytes([], [])
    with zipfile.ZipFile(BytesIO(data)) as archive:
        limit = sum(info.file_size for info in archive.infolist())
    assert extract_text("a.docx", data, limit) == ""


def test_docx_that_is_not_a_zip_is_unreadable() -> None:
    with pytest.raises(UnreadableFileError):
        extract_text("a.docx", b"data", MAX_BYTES)


@pytest.mark.parametrize("failing", ["reader", "page"])
def test_pdf_limit_reached_is_too_large(mocker: MockerFixture, failing: str) -> None:
    error = LimitReachedError("limit")
    page = mocker.Mock()
    page.extract_text.side_effect = error
    reader = mocker.Mock(is_encrypted=False, pages=[page])
    mocker.patch.object(
        extraction, "PdfReader", return_value=reader, side_effect=error if failing == "reader" else None
    )
    with pytest.raises(FileTooLargeError, match=PDF_TOO_LARGE) as info:
        extract_text("a.pdf", b"data", MAX_BYTES)
    assert info.value.code == "file_too_large"


def test_pdf_text_over_the_limit_stops_reading_pages(mocker: MockerFixture) -> None:
    pages = [mocker.Mock(), mocker.Mock(), mocker.Mock()]
    pages[0].extract_text.return_value = "x" * 60
    pages[1].extract_text.return_value = "x" * 40  # 101 characters with the join
    mocker.patch.object(extraction, "PdfReader", return_value=mocker.Mock(is_encrypted=False, pages=pages))
    with pytest.raises(FileTooLargeError, match=PDF_TOO_LARGE):
        extract_text("a.pdf", b"data", MAX_BYTES)
    pages[2].extract_text.assert_not_called()


def test_pdf_text_of_exactly_the_limit_is_returned(mocker: MockerFixture) -> None:
    pages = [mocker.Mock(), mocker.Mock()]
    pages[0].extract_text.return_value = "x" * 60
    pages[1].extract_text.return_value = "x" * 39
    mocker.patch.object(extraction, "PdfReader", return_value=mocker.Mock(is_encrypted=False, pages=pages))
    assert len(extract_text("a.pdf", b"data", MAX_BYTES)) == MAX_BYTES


def test_pdf_is_read_with_every_unpacking_limit_set_to_max_bytes(mocker: MockerFixture) -> None:
    names = ["maximum_declared_stream_length"]
    names += [f.name for f in dataclasses.fields(pypdf.Configuration) if f.name.endswith("_maximum_output_length")]
    seen: list[list[int]] = []

    def record(*_args: object) -> str:
        seen.append([getattr(pypdf.get_configuration(), name) for name in names])
        return ""

    page = mocker.Mock()
    page.extract_text.side_effect = record
    reader = mocker.Mock(is_encrypted=False, pages=[page])
    mocker.patch.object(extraction, "PdfReader", side_effect=lambda *_: record() or reader)
    before = pypdf.get_configuration()

    extract_text("a.pdf", b"data", MAX_BYTES)

    assert "array_based_stream_maximum_output_length" in names
    assert seen == [[MAX_BYTES] * len(names)] * 2  # reader construction and page extraction
    assert pypdf.get_configuration() == before
