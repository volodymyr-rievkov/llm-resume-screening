import pytest

from llm_resume_screening.text.extraction import UnreadableFileError, extract_text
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
