import pytest

from llm_resume_screening.text.cleaning import clean_text
from llm_resume_screening.text.quotes import quote_exists


@pytest.mark.parametrize(
    ("raw", "quote"),
    [
        ("Built\r\n  \ufb01nancial   systems\r\nfor banks", "\ufb01nancial systems"),
        ("He said \u201chello\u201d to the team", '"hello"'),
        ("Led the infra\u00adstructure team", "infrastructure team"),
    ],
)
def test_quote_from_raw_text_is_found_in_cleaned_text(raw: str, quote: str) -> None:
    assert quote_exists(clean_text(quote), clean_text(raw))


@pytest.mark.parametrize(
    "quote",
    ["PYTHON DEVELOPER", "", "   "],
)
def test_different_case_or_empty_quote_is_not_found(quote: str) -> None:
    assert not quote_exists(clean_text(quote), clean_text("Python developer with 5 years"))
