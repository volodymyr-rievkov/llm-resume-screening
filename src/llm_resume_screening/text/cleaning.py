"""Text cleaning; see docs/specs/resume-screening-prototype/SPEC.md section 5.2."""

import re
import unicodedata

_INVISIBLE_CHARS = re.compile("[\u200b\u200c\u200d\ufeff\u00ad]")
_HORIZONTAL_SPACE_RUN = re.compile(r"[^\S\n]+")
_NEWLINE_RUN = re.compile(r"\n{3,}")
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")


def _is_removable_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc" and char not in "\n\t"


def replace_lone_surrogates(text: str) -> str:
    """Replace code points that cannot be encoded as UTF-8."""
    return _LONE_SURROGATE.sub("\ufffd", text)


def clean_text(raw: str) -> str:
    text = unicodedata.normalize("NFKC", replace_lone_surrogates(raw))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if not _is_removable_control(c))
    text = _INVISIBLE_CHARS.sub("", text)
    # A removed character may have kept a letter from its accent.
    text = unicodedata.normalize("NFKC", text)
    text = _HORIZONTAL_SPACE_RUN.sub(" ", text)
    text = "\n".join(line.strip(" ") for line in text.split("\n"))
    text = _NEWLINE_RUN.sub("\n\n", text)
    return text.strip()


def count_meaningful_chars(text: str) -> int:
    return sum(1 for c in text if not c.isspace())
