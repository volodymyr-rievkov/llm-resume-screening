"""Quote matching; see docs/specs/resume-screening-prototype/SPEC.md section 5.3."""

import re
import unicodedata

_QUOTE_MAP = str.maketrans(
    {
        **dict.fromkeys("\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033", '"'),
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032`", "'"),
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2212", "-"),
    }
)


def normalize_for_match(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text.translate(_QUOTE_MAP)).strip()


def quote_exists(quote: str, source: str) -> bool:
    normalized = normalize_for_match(quote)
    return bool(normalized) and normalized in normalize_for_match(source)


def find_quote(quote: str, source: str) -> tuple[int, int] | None:
    """Start and end of the first match in a stored text, or None; the map keeps the offsets."""
    words = normalize_for_match(quote).split()
    if not words:
        return None
    match = re.search(r"\s+".join(map(re.escape, words)), source.translate(_QUOTE_MAP))
    return match.span() if match else None
