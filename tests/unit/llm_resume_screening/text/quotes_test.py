import pytest

from llm_resume_screening.text.quotes import normalize_for_match, quote_exists


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("\u201ca\u201d \u201e\u201f \u00ab\u00bb \u2033", '"a" "" "" "', id="double"),
        pytest.param("\u2018a\u2019 \u201a\u201b \u2032 `", "'a' '' ' '", id="single"),
        pytest.param("  a \n\t b  ", "a b", id="whitespace"),
    ],
)
def test_normalize_for_match(text: str, expected: str) -> None:
    assert normalize_for_match(text) == expected


@pytest.mark.parametrize(
    ("quote", "source", "expected"),
    [
        pytest.param("5 years of Python", "I have 5 years of Python.", True, id="exact"),
        pytest.param("5 years\nof   Python", "I have 5 years of Python.", True, id="whitespace"),
        pytest.param("He said \u201chi\u201d", 'He said "hi" today', True, id="curly-double"),
        pytest.param("it\u2019s", "it's fine", True, id="curly-apostrophe"),
        pytest.param("python", "I know Python", False, id="case"),
        pytest.param("I know Pythen", "I know Python", False, id="changed-letter"),
        pytest.param("", "abc", False, id="empty"),
        pytest.param(" \n\t", "abc", False, id="blank"),
        pytest.param("abcdef", "abc", False, id="longer-than-source"),
        pytest.param("досвід роботи", "Мій досвід роботи тут", True, id="cyrillic"),
    ],
)
def test_quote_exists(quote: str, source: str, expected: bool) -> None:
    assert quote_exists(quote, source) is expected
