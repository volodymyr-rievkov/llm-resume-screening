"""Raw text extraction from uploaded files; see docs/specs/resume-screening-prototype/SPEC.md §5.1."""

import codecs
import zipfile
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import Final

import pypdf
from docx import Document
from docx.oxml.ns import qn
from docx.oxml.text.paragraph import CT_P
from docx.oxml.text.run import CT_R
from pypdf import PageObject, PasswordType, PdfReader
from pypdf.errors import LimitReachedError

SUPPORTED_EXTENSIONS: Final = frozenset({".txt", ".md", ".pdf", ".docx"})
_PDF_UNPACKING_LIMITS: Final = (
    "maximum_declared_stream_length",
    "array_based_stream_maximum_output_length",
    "ascii85_maximum_output_length",
    "brotli_maximum_output_length",
    "embedded_files_maximum_output_length",
    "jbig2_maximum_output_length",
    "lzw_maximum_output_length",
    "run_length_maximum_output_length",
    "zlib_maximum_output_length",
)
_PDF_TOO_LARGE: Final = "The PDF file is too large when unpacked."
_DOCX_TOO_LARGE: Final = "The DOCX file is too large when unpacked."
_UTF16_BOMS: Final = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
# Word stores a second copy of the text there: the fallback of a choice, the old place of a tracked move
_REPEATED: Final = ("{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback", qn("w:moveFrom"))


class ExtractionError(Exception):
    """Base error; carries a machine-readable `code` and a human message."""

    code: str = "extraction_error"


class UnsupportedFormatError(ExtractionError):
    code = "unsupported_format"


class FileTooLargeError(ExtractionError):
    code = "file_too_large"


class UnreadableFileError(ExtractionError):
    code = "unreadable_file"


def _decode_text(data: bytes) -> str | None:
    """Decode by the UTF-16 BOM, else as UTF-8 or cp1251; None when that fails."""
    encodings = ("utf-16",) if data.startswith(_UTF16_BOMS) else ("utf-8-sig", "cp1251")
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _read_plain_text(data: bytes) -> str:
    text = _decode_text(data)
    # cp1251 accepts almost any byte, so a NUL marks a file that is not text in these encodings
    if text is None or "\0" in text:
        msg = "The text file cannot be decoded."
        raise UnreadableFileError(msg)
    return text


def _join_pages(pages: Sequence[PageObject], max_length: int) -> str:
    """Join page texts, stopping as soon as the result is longer than `max_length`."""
    parts: list[str] = []
    length = -1  # no separator before the first page
    for page in pages:
        part = page.extract_text() or ""
        parts.append(part)
        length += len(part) + 1
        if length > max_length:
            raise FileTooLargeError(_PDF_TOO_LARGE)
    return "\n".join(parts)


def _read_pdf(data: bytes, max_bytes: int) -> str:
    try:
        # context-local, so it has to be applied in the thread that reads the file
        with pypdf.apply_configuration(None, **dict.fromkeys(_PDF_UNPACKING_LIMITS, max_bytes)):
            reader = PdfReader(BytesIO(data))
            # a file with only usage restrictions opens with the empty user password
            encrypted = reader.is_encrypted and reader.decrypt("") is PasswordType.NOT_DECRYPTED
            text = "" if encrypted else _join_pages(reader.pages, max_bytes)
    except FileTooLargeError:
        raise
    except LimitReachedError as error:
        raise FileTooLargeError(_PDF_TOO_LARGE) from error
    except Exception as error:
        msg = "The PDF file cannot be read."
        raise UnreadableFileError(msg) from error
    if encrypted:
        msg = "The PDF file is encrypted."
        raise UnreadableFileError(msg)
    return text


def _check_docx_unpacked_size(data: bytes, max_bytes: int) -> None:
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > max_bytes:
            raise FileTooLargeError(_DOCX_TOO_LARGE)


def _belongs_to(run: CT_R, paragraph: CT_P) -> bool:
    """True for a run of this paragraph itself, not of one nested inside it, that is no repeated copy."""
    nearest = next(run.iterancestors(qn("w:p")))
    return nearest is paragraph and next(run.iterancestors(*_REPEATED), None) is None


def _paragraph_text(paragraph: CT_P) -> str:
    return "".join(run.text for run in paragraph.iter(qn("w:r")) if _belongs_to(run, paragraph))


def _read_docx(data: bytes, max_bytes: int) -> str:
    try:
        _check_docx_unpacked_size(data, max_bytes)
        document = Document(BytesIO(data))
        parts = [_paragraph_text(p) for p in document.element.body.iter(qn("w:p"))]
    except FileTooLargeError:
        raise
    except Exception as error:
        msg = "The DOCX file cannot be read."
        raise UnreadableFileError(msg) from error
    return "\n".join(parts)


def extract_text(filename: str, data: bytes, max_bytes: int) -> str:
    """Return the raw text of a TXT, MD, PDF or DOCX file; no cleaning or length checks."""
    if len(data) > max_bytes:
        msg = f"The file is larger than {max_bytes} bytes."
        raise FileTooLargeError(msg)
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        msg = f"Unsupported file format: {extension or 'no extension'}."
        raise UnsupportedFormatError(msg)
    if extension == ".pdf":
        return _read_pdf(data, max_bytes)
    if extension == ".docx":
        return _read_docx(data, max_bytes)
    return _read_plain_text(data)
