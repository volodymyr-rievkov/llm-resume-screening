import zipfile
from io import BytesIO

import pytest

from llm_resume_screening.text.extraction import (
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
    extract_text,
)
from tests.shared.factories.files import (
    STRUCTURED_DOCX_LINES,
    compact_docx_bytes,
    docx_bytes,
    encrypted_pdf_bytes,
    flate_pdf_bytes,
    pdf_bytes,
    structured_docx_bytes,
)

MAX_BYTES = 1_000_000
UNPACK_LIMIT = 10_000


def test_pdf_text_round_trip() -> None:
    text = extract_text("cv.pdf", pdf_bytes("Python developer (5 years)"), MAX_BYTES)
    assert "Python developer (5 years)" in text


ALGORITHMS = ["RC4-128", "AES-128", "AES-256"]


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_pdf_with_empty_user_password_is_read(algorithm: str) -> None:
    data = encrypted_pdf_bytes("Python developer", "", algorithm)
    assert "Python developer" in extract_text("cv.pdf", data, MAX_BYTES)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_pdf_with_a_user_password_is_unreadable(algorithm: str) -> None:
    data = encrypted_pdf_bytes("Python developer", "secret", algorithm)
    with pytest.raises(UnreadableFileError, match=r"The PDF file is encrypted\."):
        extract_text("cv.pdf", data, MAX_BYTES)


def test_docx_paragraphs_then_table_cells_in_order() -> None:
    data = docx_bytes(["first", "second"], ["cell a", "cell b"])
    assert extract_text("cv.docx", data, MAX_BYTES).split("\n") == [
        "first",
        "second",
        "cell a",
        "cell b",
    ]


def test_docx_structures_are_read_once_in_document_order() -> None:
    text = extract_text("cv.docx", structured_docx_bytes(), MAX_BYTES)
    assert [line for line in text.split("\n") if line] == list(STRUCTURED_DOCX_LINES)


@pytest.mark.parametrize("line", STRUCTURED_DOCX_LINES)
def test_docx_structure_text_occurs_once(line: str) -> None:
    text = extract_text("cv.docx", structured_docx_bytes(), MAX_BYTES)
    assert text.count(line) == 1


@pytest.mark.parametrize("filename", ["bad.pdf", "bad.docx"])
def test_garbage_bytes_are_unreadable(filename: str) -> None:
    with pytest.raises(UnreadableFileError):
        extract_text(filename, b"this is not a real file", MAX_BYTES)


def test_pdf_over_limit_is_rejected_before_parsing() -> None:
    with pytest.raises(FileTooLargeError):
        extract_text("cv.pdf", pdf_bytes("Python developer"), 10)


def test_docx_bytes_named_doc_are_unsupported() -> None:
    with pytest.raises(UnsupportedFormatError):
        extract_text("cv.doc", docx_bytes(["text"], []), MAX_BYTES)


def test_undecodable_txt_is_unreadable() -> None:
    with pytest.raises(UnreadableFileError):
        extract_text("cv.txt", b"\x98", MAX_BYTES)


def test_docx_with_malformed_document_xml_is_unreadable() -> None:
    source, target = BytesIO(docx_bytes(["text"], [])), BytesIO()
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            content = b"<w:document><unclosed>" if item.filename == "word/document.xml" else zin.read(item.filename)
            zout.writestr(item, content)
    with pytest.raises(UnreadableFileError):
        extract_text("cv.docx", target.getvalue(), MAX_BYTES)


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("cv.docx", compact_docx_bytes("a" * 5 * UNPACK_LIMIT)),
        # operators only: no text comes out, so nothing but the decompression limit can reject it
        ("cv.pdf", flate_pdf_bytes(b"q Q " * UNPACK_LIMIT)),
    ],
    ids=["docx", "pdf"],
)
def test_small_file_that_unpacks_over_the_limit_is_too_large(filename: str, data: bytes) -> None:
    assert len(data) < UNPACK_LIMIT
    extract_text(filename, data, MAX_BYTES)  # readable under a generous limit
    with pytest.raises(FileTooLargeError, match="unpacked"):
        extract_text(filename, data, UNPACK_LIMIT)
