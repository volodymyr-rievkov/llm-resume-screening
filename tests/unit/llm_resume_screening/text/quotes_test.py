import pytest

from llm_resume_screening.text.quotes import normalize_for_match, quote_exists


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("\u201ca\u201d \u201e\u201f \u00ab\u00bb \u2033", '"a" "" "" \'\'', id="double"),
        pytest.param("\u2018a\u2019 \u201a\u201b \u2032 `", "'a' '' ' '", id="single"),
        pytest.param("  a \n\t b  ", "a b", id="whitespace"),
    ],
)
def test_normalize_for_match(text: str, expected: str) -> None:
    assert normalize_for_match(text) == expected


@pytest.mark.parametrize("dash", ["\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"])
def test_normalize_for_match_maps_dash_variants(dash: str) -> None:
    assert normalize_for_match(f"a{dash}b") == "a-b"


@pytest.mark.parametrize(
    ("quote", "source", "expected"),
    [
        pytest.param("5 years of Python", "I have 5 years of Python.", True, id="exact"),
        pytest.param("5 years\nof   Python", "I have 5 years of Python.", True, id="whitespace"),
        pytest.param("He said \u201chi\u201d", 'He said "hi" today', True, id="curly-double"),
        pytest.param("it\u2019s", "it's fine", True, id="curly-apostrophe"),
        pytest.param("hands\u2011on", "previous hands-on experience", True, id="dash-in-quote"),
        pytest.param("hands-on", "previous hands\u2011on experience", True, id="dash-in-source"),
        pytest.param("hands\u2011on", "hands on", False, id="dash-vs-space"),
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


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        pytest.param("\u2116 5", "No 5", id="numero-in-quote"),
        pytest.param("No 5", "\u2116 5", id="numero-in-source"),
        pytest.param("Python\u2026", "Python...", id="ellipsis-in-quote"),
        pytest.param("Python...", "Python\u2026", id="ellipsis-in-source"),
        pytest.param("m\u00b2", "m2", id="superscript-in-quote"),
        pytest.param("m2", "m\u00b2", id="superscript-in-source"),
    ],
)
def test_quote_exists_ignores_compatibility_forms(quote: str, source: str) -> None:
    assert quote_exists(quote, source)


def test_quote_exists_rejects_another_word_next_to_compatibility_forms() -> None:
    assert not quote_exists("\u2116 5 Java\u2026", "No 5 Python...")
