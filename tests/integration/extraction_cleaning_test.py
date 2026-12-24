import pytest

from llm_resume_screening.text.cleaning import clean_text, count_meaningful_chars
from llm_resume_screening.text.extraction import extract_text
from tests.shared.factories.files import docx_bytes, pdf_bytes

MAX_BYTES = 1_000_000


def test_pdf_text_is_cleaned() -> None:
    raw = extract_text("cv.pdf", pdf_bytes("Python developer (5 years)"), MAX_BYTES)
    assert clean_text(raw) == "Python developer (5 years)"


def test_docx_blank_paragraphs_and_spaced_cells_are_collapsed() -> None:
    data = docx_bytes(["first", "", "", "", "second"], ["cell  a", " cell b "])
    cleaned = clean_text(extract_text("cv.docx", data, MAX_BYTES))
    assert "\n\n\n" not in cleaned
    assert "  " not in cleaned
    assert cleaned == "first\n\nsecond\ncell a\ncell b"


def test_txt_with_bom_crlf_tab_and_invisible_chars_is_clean() -> None:
    data = "\ufeffHello\tWor\u200bld\r\nsoft\u00adware".encode()
    assert clean_text(extract_text("cv.txt", data, MAX_BYTES)) == "Hello World\nsoftware"


def test_cp1251_cyrillic_txt_round_trips() -> None:
    text = "Привіт, світе"
    assert clean_text(extract_text("cv.txt", text.encode("cp1251"), MAX_BYTES)) == text


def test_utf16_txt_round_trips() -> None:
    text = "Привіт, світе\nPython developer"
    assert clean_text(extract_text("cv.txt", text.encode("utf-16"), MAX_BYTES)) == text


@pytest.mark.parametrize(
    ("filename", "data", "expected"),
    [
        ("cv.txt", b"a b\n\nc", 3),
        ("cv.md", "  # Заголовок  \n".encode(), 10),
        ("cv.pdf", pdf_bytes("ab cd"), 4),
        ("cv.docx", docx_bytes(["a b"], ["c"]), 3),
    ],
)
def test_meaningful_chars_of_cleaned_text(filename: str, data: bytes, expected: int) -> None:
    cleaned = clean_text(extract_text(filename, data, MAX_BYTES))
    assert count_meaningful_chars(cleaned) == expected
