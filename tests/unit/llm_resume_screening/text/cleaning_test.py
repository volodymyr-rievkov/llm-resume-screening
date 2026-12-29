import pytest

from llm_resume_screening.text.cleaning import clean_text, count_meaningful_chars, replace_lone_surrogates


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("\ufb01nance", "finance", id="nfkc-ligature"),
        pytest.param("\uff21\uff22", "AB", id="nfkc-fullwidth"),
        pytest.param("a\r\nb", "a\nb", id="crlf"),
        pytest.param("a\rb", "a\nb", id="cr"),
        pytest.param("a\x00b\x07c\x7fd", "abcd", id="control-chars"),
        pytest.param("a\u200bb\u200cc\u200dd\ufeffe", "abcde", id="zero-width"),
        pytest.param("co\u00adoperate", "cooperate", id="soft-hyphen"),
        pytest.param("Cafe\u200b\u0301", "Caf\u00e9", id="accent-after-zero-width"),
        pytest.param("Cafe\u00ad\u0301", "Caf\u00e9", id="accent-after-soft-hyphen"),
        pytest.param("Cafe\x07\u0301", "Caf\u00e9", id="accent-after-control-char"),
        pytest.param("a\tb", "a b", id="tab"),
        pytest.param("a   b \t c", "a b c", id="space-runs"),
        pytest.param("a\u00a0\u00a0b", "a b", id="nbsp-runs"),
        pytest.param("a  \n  b  ", "a\nb", id="line-strip"),
        pytest.param("a\n\n\n\nb", "a\n\nb", id="many-newlines"),
        pytest.param("a\n\nb", "a\n\nb", id="two-newlines-kept"),
        pytest.param("  \n a \n  ", "a", id="outer-strip"),
        pytest.param("", "", id="empty"),
        pytest.param("a\ud800b", "a\ufffdb", id="lone-surrogate"),
    ],
)
def test_clean_text_steps(raw: str, expected: str) -> None:
    assert clean_text(raw) == expected


@pytest.mark.parametrize("token", ["C++", "C#", ".NET", "Node.js"])
def test_clean_text_keeps_punctuation(token: str) -> None:
    assert token in clean_text(f"  Skills: {token}, Python  ")


def test_clean_text_is_idempotent_for_a_separated_accent() -> None:
    once = clean_text("Cafe\u200b\u0301 owner")
    assert clean_text(once) == once


def test_clean_text_is_idempotent() -> None:
    raw = "\udfff \ufeff \ufb01 C++ \r\n\t Node.js\u00ad \r\r\r\n\n\n  .NET \x00 \u200b end  \n\n"
    once = clean_text(raw)
    assert clean_text(once) == once


def test_count_meaningful_chars() -> None:
    assert count_meaningful_chars("  a b\n") == 2
    assert count_meaningful_chars("") == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("a\ud800b", "a\ufffdb", id="lone-high"),
        pytest.param("a\udfffb", "a\ufffdb", id="lone-low"),
        pytest.param("\udc00\ud800", "\ufffd\ufffd", id="reversed-pair"),
        pytest.param("\ud7ff \ue000 \U0001f600 plain", "\ud7ff \ue000 \U0001f600 plain", id="plain"),
    ],
)
def test_replace_lone_surrogates(raw: str, expected: str) -> None:
    assert replace_lone_surrogates(raw) == expected
