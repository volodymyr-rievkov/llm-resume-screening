"""Raw text extraction from uploaded files; see specs/resume-screening-prototype/SPEC.md §5.1."""

import zipfile
from io import BytesIO
from pathlib import Path
from typing import Final

from docx import Document
from pypdf import PdfReader
from pypdf.errors import PyPdfError

SUPPORTED_EXTENSIONS: Final = frozenset({".txt", ".md", ".pdf", ".docx"})


class ExtractionError(Exception):
    """Base error; carries a machine-readable `code` and a human message."""

    code: str = "extraction_error"


class UnsupportedFormatError(ExtractionError):
    code = "unsupported_format"


class FileTooLargeError(ExtractionError):
    code = "file_too_large"


class UnreadableFileError(ExtractionError):
    code = "unreadable_file"


def _read_plain_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1251")
    except UnicodeDecodeError as error:
        msg = "The text file cannot be decoded."
        raise UnreadableFileError(msg) from error


def _read_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            msg = "The PDF file is encrypted."
            raise UnreadableFileError(msg)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except PyPdfError as error:
        msg = "The PDF file cannot be read."
        raise UnreadableFileError(msg) from error


def _read_docx(data: bytes) -> str:
    try:
        document = Document(BytesIO(data))
        parts = [paragraph.text for paragraph in document.paragraphs]
        parts.extend(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    except (zipfile.BadZipFile, KeyError, ValueError) as error:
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
        return _read_pdf(data)
    if extension == ".docx":
        return _read_docx(data)
    return _read_plain_text(data)
