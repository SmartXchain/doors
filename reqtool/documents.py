"""Turn customer documents (PDF, Word, PowerPoint) into row-number / text rows.

Pure functions: bytes in, rows and a report out. Nothing here reaches the network.
"""
from __future__ import annotations

import io
import re
from typing import Literal, Optional

from pydantic import BaseModel

from reqtool.models import Row

NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"
MIN_PAGE_CHARS = 20   # a page with fewer non-whitespace characters counts as "no text"


class ConversionError(ValueError):
    """The file cannot be turned into rows; the message is shown to the engineer."""


class TableNote(BaseModel):
    label: str                  # "TABLE III", "Table 2", "Table on page 4"
    where: str                  # "page 14", "slide 3", "after 3.2 Materials"
    page: Optional[int] = None  # PDF page or slide number, for links
    ok: bool = True
    reason: str = ""


class DocumentReport(BaseModel):
    kind: Literal["csv", "pdf", "docx", "pptx"]
    pages: int = 0                      # pages (PDF) or slides (PowerPoint)
    tables: list[TableNote] = []
    no_text_pages: list[int] = []       # PDF pages with (almost) no text
    figures: list[str] = []             # Word/PowerPoint pictures and charts

    @property
    def tables_found(self) -> int:
        return len(self.tables)

    @property
    def tables_not_extracted(self) -> list[TableNote]:
        return [t for t in self.tables if not t.ok]


def _clean(line: str) -> str:
    return " ".join(line.split())


def _pdf_pages(data: bytes) -> list[list[str]]:
    """The text lines of each page, whitespace collapsed, blanks dropped (pypdf)."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ConversionError("This file could not be read as PDF: it is password-protected")
        pages = []
        for page in reader.pages:
            lines = [_clean(line) for line in (page.extract_text() or "").splitlines()]
            pages.append([line for line in lines if line])
        return pages
    except ConversionError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, OSError) as exc:
        raise ConversionError(f"This file could not be read as PDF: {exc}") from None


# "TABLE IV." / "TABLE 3." / "TABLE A-II." at the start of a line; a label must end with a period
CAPTION_RX = re.compile(r"^TABLE\s+(?:[A-Z]-)?(?:[IVXLC]+|\d+)(?=\.(?:\s|$))")
CONTENTS_RX = re.compile(r"\.{4,}")   # dot leaders: a list-of-tables entry, not a caption
NO_TABLE = "caption found but no table could be read"


def _table_quality(cells: list[list[Optional[str]]]) -> tuple[bool, str]:
    """Whether pdfplumber's extracted cells are usable, and why not."""
    if len(cells) < 2 or max((len(r) for r in cells), default=0) < 2:
        return False, "fewer than 2 rows or columns came out"
    flat = [c for r in cells for c in r]
    empty = sum(1 for c in flat if c is None or not str(c).strip())
    if empty * 2 > len(flat):
        return False, f"{empty} of {len(flat)} cells came out empty"
    return True, ""


def _pdf_tables(data: bytes, n_pages: int) -> list[list[tuple[bool, str]]]:
    """Per page, the quality of each table pdfplumber finds (no tables if it cannot read the file)."""
    import pdfplumber
    found: list[list[tuple[bool, str]]] = [[] for _ in range(n_pages)]
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages[:n_pages]):
                found[i] = [_table_quality(t.extract()) for t in page.find_tables()]
    except Exception:   # noqa: BLE001 — unreadable to pdfplumber: captions then show as not extracted
        pass
    return found


def _table_notes(pages: list[list[str]], found: list[list[tuple[bool, str]]]) -> list[TableNote]:
    """Pair tables with their "TABLE …" captions; a caption with no table is a note too.

    A caption with no table on its page may belong to a table at the top of the next page.
    A label seen before (a continued table) is merged into its first note, and so is a
    table with no caption that comes first on the page right after a page with a table."""
    notes: list[TableNote] = []
    by_label: dict[str, TableNote] = {}

    def merge(note: TableNote, page: int, ok: bool, reason: str) -> None:
        if note.ok and not ok:
            note.ok, note.reason = False, f"{reason} on page {page}"

    def add(label: str, page: int, ok: bool, reason: str, captioned: bool) -> TableNote:
        if captioned and label in by_label:
            merge(by_label[label], page, ok, reason)
            return by_label[label]
        note = TableNote(label=label, where=f"page {page}", page=page, ok=ok, reason=reason)
        notes.append(note)
        if captioned:
            by_label[label] = note
        return note

    pending: list[tuple[str, int]] = []
    last: TableNote | None = None          # the table on the previous page, if it had one
    for n, (lines, tables) in enumerate(zip(pages, found), start=1):
        captions = [m.group(0) for m in (CAPTION_RX.match(line) for line in lines
                                         if not CONTENTS_RX.search(line)) if m]
        queue = pending + [(c, n) for c in captions]
        pending = []
        current: TableNote | None = None
        for i, (ok, reason) in enumerate(tables):
            if queue:
                label, _ = queue.pop(0)
                current = add(label, n, ok, reason, captioned=True)
            elif i == 0 and last is not None:
                merge(last, n, ok, reason)
                current = last
            else:
                current = add(f"Table on page {n}", n, ok, reason, captioned=False)
        last = current
        for label, cap_page in queue:
            if cap_page == n:
                pending.append((label, cap_page))
            elif label not in by_label:
                add(label, cap_page, False, NO_TABLE, captioned=True)
    for label, cap_page in pending:
        if label not in by_label:
            add(label, cap_page, False, NO_TABLE, captioned=True)
    return notes


EMPTY_TABLE = "table has no text"


def _row_text(row) -> tuple[str, int]:
    """A table row as "cell | cell" (a merged cell once), and how many cells had text."""
    texts, seen = [], set()
    for cell in row.cells:
        if id(cell._tc) in seen:
            continue
        seen.add(id(cell._tc))
        text = _clean(cell.text)
        if text:
            texts.append(text)
    return " | ".join(texts), len(texts)


def docx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    """Paragraphs and table rows in document order; headers, footers and nested tables left out."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:   # noqa: BLE001 — any parse failure is shown to the engineer
        raise ConversionError(f"This file could not be read as Word: {exc}") from None
    report = DocumentReport(kind="docx")
    rows: list[Row] = []
    heading = ""

    def where() -> str:
        return f"after {heading}" if heading else "at start"

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = _clean(para.text)
            if child.xpath(".//w:drawing"):
                report.figures.append(f"picture {where()}")
            if text:
                rows.append(Row(number=len(rows) + 1, text=text))
                if (para.style.name or "").startswith("Heading"):
                    heading = text
        elif tag == "tbl":
            table = Table(child, doc)
            filled = 0
            for row in table.rows:
                text, count = _row_text(row)
                filled += count
                if text:
                    rows.append(Row(number=len(rows) + 1, text=text))
            n = len(report.tables) + 1
            report.tables.append(TableNote(label=f"Table {n}", where=where(), ok=filled > 0,
                                           reason="" if filled else EMPTY_TABLE))
    if not rows:
        raise ConversionError(NO_TEXT)
    return rows, report


def _slide_shapes(shapes) -> list:
    """Shapes top to bottom, then left to right, with group shapes flattened."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    flat = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            flat.extend(_slide_shapes(shape.shapes))
        else:
            flat.append(shape)
    return sorted(flat, key=lambda s: (s.top or 0, s.left or 0))


def pptx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    """Slide by slide: text-box paragraphs and table rows; speaker notes left out."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    try:
        prs = Presentation(io.BytesIO(data))
        slides = list(prs.slides)
    except Exception as exc:   # noqa: BLE001 — any parse failure is shown to the engineer
        raise ConversionError(f"This file could not be read as PowerPoint: {exc}") from None
    report = DocumentReport(kind="pptx", pages=len(slides))
    rows: list[Row] = []
    for n, slide in enumerate(slides, start=1):
        for shape in _slide_shapes(slide.shapes):
            if getattr(shape, "has_chart", False) and shape.has_chart:
                report.figures.append(f"chart on slide {n}")
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                report.figures.append(f"picture on slide {n}")
            elif getattr(shape, "has_table", False) and shape.has_table:
                filled = 0
                for row in shape.table.rows:
                    text, count = _row_text(row)
                    filled += count
                    if text:
                        rows.append(Row(number=len(rows) + 1, text=text))
                report.tables.append(TableNote(label=f"Table on slide {n}", where=f"slide {n}", page=n,
                                               ok=filled > 0, reason="" if filled else EMPTY_TABLE))
            elif shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = _clean(para.text)
                    if text:
                        rows.append(Row(number=len(rows) + 1, text=text))
    if not rows:
        raise ConversionError(NO_TEXT)
    return rows, report


MAX_BYTES = 50 * 1024 * 1024


def convert_document(data: bytes, file_name: str) -> tuple[list[Row], DocumentReport]:
    """Rows and report for a PDF, Word or PowerPoint file, chosen by its extension."""
    readers = {".pdf": pdf_to_rows, ".docx": docx_to_rows, ".pptx": pptx_to_rows}
    ext = ("." + file_name.rsplit(".", 1)[-1].lower()) if "." in file_name else ""
    if ext in (".doc", ".ppt"):
        raise ConversionError("Old Word/PowerPoint format: save it as .docx/.pptx first")
    if ext not in readers:
        raise ConversionError("The file must be a .csv, .pdf, .docx or .pptx file")
    if len(data) > MAX_BYTES:
        raise ConversionError("The file is larger than 50 MB")
    return readers[ext](data)


def pdf_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    pages = _pdf_pages(data)
    report = DocumentReport(kind="pdf", pages=len(pages))
    report.tables = _table_notes(pages, _pdf_tables(data, len(pages)))
    rows: list[Row] = []
    for n, lines in enumerate(pages, start=1):
        if sum(len(line.replace(" ", "")) for line in lines) < MIN_PAGE_CHARS:
            report.no_text_pages.append(n)
        for line in lines:
            rows.append(Row(number=len(rows) + 1, text=line))
    if not pages or len(report.no_text_pages) == len(pages):
        raise ConversionError(NO_TEXT)
    return rows, report
