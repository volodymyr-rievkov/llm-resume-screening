import pytest

from llm_resume_screening.text.cleaning import clean_text
from llm_resume_screening.text.quotes import find_quote, normalize_for_match, quote_exists


@pytest.mark.parametrize(
    ("raw", "quote"),
    [
        ("Built\r\n  \ufb01nancial   systems\r\nfor banks", "\ufb01nancial systems"),
        ("He said \u201chello\u201d to the team", '"hello"'),
        ("Needs 6-7 years of hands-on work", "6\u20117 years of hands\u2011on"),
        ("Led the infra\u00adstructure team", "infrastructure team"),
    ],
)
def test_quote_from_raw_text_is_found_in_cleaned_text(raw: str, quote: str) -> None:
    assert quote_exists(clean_text(quote), clean_text(raw))


@pytest.mark.parametrize("quote", ["\u2116 5", "Python\u2026", "40 m\u00b2"])
def test_uncleaned_quote_is_found_in_cleaned_text(quote: str) -> None:
    raw = "Project \u2116 5:  Python\u2026\r\nOffice of 40 m\u00b2"
    assert quote_exists(quote, clean_text(raw))


@pytest.mark.parametrize(
    "quote",
    ["PYTHON DEVELOPER", "", "   "],
)
def test_different_case_or_empty_quote_is_not_found(quote: str) -> None:
    assert not quote_exists(clean_text(quote), clean_text("Python developer with 5 years"))


NOISY = (
    "\ufeff  \U0001f600 Jane\u200b Doe\r\n\r\n\r\n\r\nBuilt\t\t\ufb01nancial\u00a0\u00a0 systems \r\n"
    "Said \u201chello\u201d \u2014 6\u20117 years of hands\u2013on work\x07\r"
    "Project \u2116 5: Python\u2026 (C++) [40 m\u00b2]\r\nLed the infra\u00adstructure team  \nCafe\u200b\u0301 owner"
)


@pytest.mark.parametrize(
    "quote",
    [
        "Jane Doe",
        "Jane Doe Built \ufb01nancial systems",
        '"hello" - 6-7 years of hands-on work',
        "\u2116 5: Python...",
        "(C++) [40 m2]",
        "infrastructure team",
        "Caf\u00e9 owner",
        "Doe\n\nBuilt",
        "Java",
        "jane doe",
        "infra structure",
        " ",
        "",
    ],
)
def test_place_is_found_exactly_when_the_quote_exists(quote: str) -> None:
    source = clean_text(NOISY)

    place = find_quote(quote, source)

    assert (place is not None) is quote_exists(quote, source)
    if place:
        assert normalize_for_match(source[place[0] : place[1]]) == normalize_for_match(quote)
