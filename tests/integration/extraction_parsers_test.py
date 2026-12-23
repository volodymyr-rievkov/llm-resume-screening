import zipfile
from io import BytesIO

import pytest

from llm_resume_screening.text.extraction import (
    FileTooLargeError,
    UnreadableFileError,
    UnsupportedFormatError,
    extract_text,
)
from tests.shared.factories.files import docx_bytes, pdf_bytes

MAX_BYTES = 1_000_000


def test_pdf_text_round_trip() -> None:
    text = extract_text("cv.pdf", pdf_bytes("Python developer (5 years)"), MAX_BYTES)
    assert "Python developer (5 years)" in text


def test_docx_paragraphs_then_table_cells_in_order() -> None:
    data = docx_bytes(["first", "second"], ["cell a", "cell b"])
    assert extract_text("cv.docx", data, MAX_BYTES).split("\n") == [
        "first",
        "second",
        "cell a",
        "cell b",
    ]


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
