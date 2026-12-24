"""Byte factories for PDF and DOCX files used by extraction tests."""

import zipfile
from collections.abc import Sequence
from io import BytesIO
from typing import Final

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml import parse_xml
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject


def pdf_bytes(text: str) -> bytes:
    """Build a minimal one-page PDF (Helvetica, ASCII text) with correct xref offsets."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("ascii")
    xref_offset = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n").encode("ascii")
    return bytes(out)


def encrypted_pdf_bytes(text: str, user_password: str, algorithm: str) -> bytes:
    """Build the `pdf_bytes` file encrypted with the given user password and algorithm."""
    writer = PdfWriter(clone_from=BytesIO(pdf_bytes(text)))
    writer.encrypt(user_password, owner_password="owner", algorithm=algorithm)  # noqa: S106
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _saved(document: DocxDocument) -> bytes:
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def docx_bytes(paragraphs: list[str], table_cells: list[str], closing: Sequence[str] = ()) -> bytes:
    """Build a DOCX: the paragraphs, a one-row table holding the cells, then the closing paragraphs."""
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    if table_cells:
        row = document.add_table(rows=1, cols=len(table_cells)).rows[0]
        for cell, text in zip(row.cells, table_cells, strict=True):
            cell.text = text
    for paragraph in closing:
        document.add_paragraph(paragraph)
    return _saved(document)


# the lines of `structured_docx_bytes`, in document order
STRUCTURED_DOCX_LINES: Final = (
    "opening paragraph",
    "block content control",
    "skills: inline content control",
    "cell merged over columns",
    "nested table cell",
    "cell merged over rows",
    "first row neighbour",
    "second row neighbour",
    "text box host",
    "text box content",
    "alternate content around whole runs",
    "between the places of the move",
    "moved by a tracked change",
    "closing paragraph",
)

_WORD_NS: Final = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_TEXT_BOX_NS: Final = (
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml"'
)


def _block_control(text: str) -> str:
    return f"<w:sdt {_WORD_NS}><w:sdtContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:sdtContent></w:sdt>"


def _inline_control(text: str) -> str:
    return f"<w:sdt {_WORD_NS}><w:sdtContent><w:r><w:t>{text}</w:t></w:r></w:sdtContent></w:sdt>"


def _text_box_run(text: str) -> str:
    """A run holding a text box the way Word stores it: the same text in Choice and Fallback."""
    content = f"<w:txbxContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:txbxContent>"
    return (
        f"<w:r {_WORD_NS} {_TEXT_BOX_NS}><mc:AlternateContent>"
        f'<mc:Choice Requires="wps"><w:drawing><wps:txbx>{content}</wps:txbx></w:drawing></mc:Choice>'
        f"<mc:Fallback><w:pict><v:textbox>{content}</v:textbox></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r>"
    )


def _alternate_runs(text: str) -> str:
    """Whole runs offered twice, directly in a paragraph: the same text in Choice and Fallback."""
    run = f"<w:r><w:t>{text}</w:t></w:r>"
    return (
        f"<mc:AlternateContent {_WORD_NS} {_TEXT_BOX_NS}>"
        f'<mc:Choice Requires="wps">{run}</mc:Choice><mc:Fallback>{run}</mc:Fallback>'
        "</mc:AlternateContent>"
    )


def _tracked_move(place: str, text: str) -> str:
    """One end of a tracked move; `place` is `moveFrom` (the old place) or `moveTo`."""
    return f'<w:{place} {_WORD_NS} w:id="1" w:author="editor"><w:r><w:t>{text}</w:t></w:r></w:{place}>'


def structured_docx_bytes() -> bytes:
    """Build a DOCX with content controls, merged and nested tables, a text box and repeated copies."""
    opening, block, inline, columns, nested, rows, first, second, host, box, *rest = STRUCTURED_DOCX_LINES
    alternate, between, moved, closing = rest
    label, control = inline.split(" ", 1)
    document = Document()
    document.add_paragraph(opening)
    anchor = document.add_paragraph(f"{label} ")
    anchor._p.addprevious(parse_xml(_block_control(block)))
    anchor._p.append(parse_xml(_inline_control(control)))

    wide = document.add_table(rows=1, cols=3)
    merged = wide.cell(0, 0).merge(wide.cell(0, 2))
    merged.text = columns
    merged.add_table(rows=1, cols=1).cell(0, 0).text = nested

    tall = document.add_table(rows=2, cols=2)
    tall.cell(0, 0).merge(tall.cell(1, 0)).text = rows
    tall.cell(0, 1).text = first
    tall.cell(1, 1).text = second

    document.add_paragraph(host)._p.append(parse_xml(_text_box_run(box)))
    document.add_paragraph()._p.append(parse_xml(_alternate_runs(alternate)))
    document.add_paragraph()._p.append(parse_xml(_tracked_move("moveFrom", moved)))
    document.add_paragraph(between)
    document.add_paragraph()._p.append(parse_xml(_tracked_move("moveTo", moved)))
    document.add_paragraph(closing)
    return _saved(document)


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    """Build a deflated zip holding the given entries."""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def compact_docx_bytes(paragraph: str) -> bytes:
    """Build the smallest DOCX (no styles or theme) with one paragraph."""
    ooxml = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    parts = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{ooxml}"/></Types>'
        ),
        "_rels/.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{office}" Target="word/document.xml"/></Relationships>'
        ),
        "word/document.xml": (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p></w:body></w:document>"
        ),
    }
    return zip_bytes({name: content.encode() for name, content in parts.items()})


def flate_pdf_bytes(content: bytes) -> bytes:
    """Build a one-page PDF (with a font) whose content stream is `content`, FlateDecode compressed."""
    writer = PdfWriter(clone_from=BytesIO(pdf_bytes("")))  # pypdf skips the content of a page without fonts
    stream = DecodedStreamObject()
    stream.set_data(content)
    writer.pages[0][NameObject("/Contents")] = writer._add_object(stream.flate_encode())
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
