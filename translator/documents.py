"""Turn customer documents (PDF, Word, PowerPoint) into row-number / text rows.

Pure functions: bytes in, rows and a report out. Nothing here reaches the network.
"""
from __future__ import annotations

import io
import re
from typing import Literal, Optional

from pydantic import BaseModel

from translator.records import Row

NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"
MIN_PAGE_CHARS = 20   # a page with fewer non-whitespace characters counts as "no text"
SCRAMBLED = "text in the rows may be scrambled"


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

    @property
    def tables_scrambled(self) -> list[TableNote]:
        """Read as a table, but its rows did not come out whole in the text rows."""
        return [t for t in self.tables if not t.ok and t.reason.startswith(SCRAMBLED)]

    @property
    def tables_unreadable(self) -> list[TableNote]:
        """Not read as a table at all (empty, no rows or columns, or a caption with no table)."""
        return [t for t in self.tables if not t.ok and not t.reason.startswith(SCRAMBLED)]


def _clean(line: str) -> str:
    return " ".join(line.split())


def _pdf_pages(data: bytes) -> list[list[str]]:
    """The text lines of each page, whitespace collapsed, blanks dropped (pypdf)."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # many PDFs only restrict printing/copying: they open with an empty password
            try:
                opened = reader.decrypt("")
            except (PyPdfError, NotImplementedError, ValueError):
                opened = 0
            if not opened:
                raise ConversionError("This file could not be read as PDF: it is password-protected")
        pages = []
        for page in reader.pages:
            lines = [_clean(line) for line in (page.extract_text() or "").splitlines()]
            pages.append([line for line in lines if line])
        return pages
    except ConversionError:
        raise
    except Exception as exc:   # noqa: BLE001 — any parse failure of an untrusted file is shown to the engineer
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


def _in_order(cells: list[str], line: str) -> bool:
    """Whether every cell's text appears in this line, left to right."""
    at = 0
    for cell in cells:
        found = line.find(cell, at)
        if found < 0:
            return False
        at = found + len(cell)
    return True


def _rows_intact(cells: list[list[Optional[str]]], lines: list[str]) -> tuple[bool, str]:
    """Whether each table row came out whole in the page's text lines (the rows the engineer reviews).

    A table row is intact when one line holds all its cells' text, in order. A cell that
    wrapped onto several lines, or text read column by column, breaks this."""
    table_rows = [[_clean(c) for c in row if c and _clean(c)] for row in cells]
    table_rows = [r for r in table_rows if r]
    broken = sum(1 for r in table_rows if not any(_in_order(r, line) for line in lines))
    if broken:
        return False, f"{SCRAMBLED}: {broken} of {len(table_rows)} table rows are split or out of order"
    return True, ""


def _check_table(cells: list[list[Optional[str]]], lines: list[str]) -> tuple[bool, str]:
    ok, reason = _table_quality(cells)
    return _rows_intact(cells, lines) if ok else (ok, reason)


Found = tuple[bool, str, float]   # ok, reason, top of the table on its page


def _pdf_tables(data: bytes, pages: list[list[str]]) -> tuple[list[list[Found]], list[list[float]]]:
    """Per page: each table pdfplumber finds (quality and position), and where captions sit.

    A table pdfplumber reads is also checked against the page's text lines (pypdf), which
    are what becomes the rows. No tables if pdfplumber cannot read the file: every caption
    then shows as not extracted."""
    import pdfplumber
    n_pages = len(pages)
    found: list[list[Found]] = [[] for _ in range(n_pages)]
    caption_tops: list[list[float]] = [[] for _ in range(n_pages)]
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages[:n_pages]):
                found[i] = [(*_check_table(t.extract(), pages[i]), t.bbox[1]) for t in page.find_tables()]
                caption_tops[i] = [line["top"] for line in page.extract_text_lines()
                                   if CAPTION_RX.match(_clean(line["text"])) and not CONTENTS_RX.search(line["text"])]
    except Exception:   # noqa: BLE001 — see docstring
        pass
    return found, caption_tops


def _table_notes(pages: list[list[str]], found: list[list[Found]],
                 caption_tops: list[list[float]] | None = None) -> list[TableNote]:
    """Pair tables with their "TABLE …" captions; a caption with no table is a note too.

    - A caption with no table on its page may belong to a table at the top of the next page.
    - A label seen before (a continued table) is merged into its first note; if that page
      has no readable table, the table is marked not extracted.
    - A table that comes first on a page, above any caption, right after a page with a
      table, is that table continuing."""
    caption_tops = caption_tops or [[] for _ in pages]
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

    def no_table(label: str, page: int, continued: bool) -> None:
        if label not in by_label:
            add(label, page, False, NO_TABLE, captioned=True)
        elif continued:   # "TABLE III. … - Continued" with no readable table on that page
            merge(by_label[label], page, False, NO_TABLE)
        # otherwise the line is a reference to a table already noted (a sentence wrapped onto "TABLE III.")

    Caption = tuple[str, int, bool]   # label, page, says "continued"
    pending: list[Caption] = []
    last: TableNote | None = None          # the table on the previous page, if it had one
    for n, (lines, tables, tops) in enumerate(zip(pages, found, caption_tops), start=1):
        captions: list[Caption] = []
        for line in lines:
            m = None if CONTENTS_RX.search(line) else CAPTION_RX.match(line)
            if m:
                captions.append((m.group(0), n, "continued" in line.lower()))
        # a label seen again before its table: the later line is the caption, the earlier a reference
        queue: list[Caption] = []
        for cap in pending + captions:
            queue = [q for q in queue if q[0] != cap[0]] + [cap]
        carried = any(q[1] < n for q in queue)
        pending = []
        first_caption = min(tops) if tops else None
        current: TableNote | None = None
        for i, (ok, reason, top) in enumerate(tables):
            above_captions = (not captions) or (first_caption is not None and top < first_caption)
            if i == 0 and last is not None and not carried and above_captions:
                merge(last, n, ok, reason)
                current = last
            elif queue:
                label = queue.pop(0)[0]
                current = add(label, n, ok, reason, captioned=True)
            else:
                current = add(f"Table on page {n}", n, ok, reason, captioned=False)
        last = current
        for cap in queue:
            if cap[1] == n:
                pending.append(cap)
            else:
                no_table(*cap)
    for cap in pending:
        no_table(*cap)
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


MAX_UNZIPPED = 500 * 1024 * 1024   # Word/PowerPoint are zip files: refuse "zip bombs" before parsing


def _check_unzipped(data: bytes) -> None:
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(info.file_size for info in z.infolist())
    except (zipfile.BadZipFile, ValueError, OSError):
        return   # not a zip: the reader reports it as unreadable
    if total > MAX_UNZIPPED:
        raise ConversionError("The file expands to more than 500 MB when opened")


PICTURE_XPATH = ".//w:drawing|.//w:pict"


def docx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    """Paragraphs and table rows in document order, including content controls and nested
    tables; headers and footers left out. Pictures (also inside tables) are listed."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    _check_unzipped(data)
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:   # noqa: BLE001 — any parse failure is shown to the engineer
        raise ConversionError(f"This file could not be read as Word: {exc}") from None
    report = DocumentReport(kind="docx")
    rows: list[Row] = []
    heading = ""

    def where() -> str:
        return f"after {heading}" if heading else "at start"

    def add_row(text: str) -> None:
        if text:
            rows.append(Row(number=len(rows) + 1, text=text))

    def table(element) -> None:
        tbl = Table(element, doc)
        label = f"Table {len(report.tables) + 1}"
        note = TableNote(label=label, where=where())
        report.tables.append(note)
        filled, pictures, nested = 0, 0, []
        for row in tbl.rows:
            text, count = _row_text(row)
            filled += count
            add_row(text)
            for tc in dict.fromkeys(cell._tc for cell in row.cells):   # merged cells once
                for child in tc.iterchildren():
                    tag = child.tag.rsplit("}", 1)[-1]
                    if tag == "p":
                        pictures += len(child.xpath(PICTURE_XPATH))
                    elif tag == "tbl":
                        nested.append(child)
            for child in nested:
                table(child)
            nested = []
        report.figures.extend([f"picture in {label} {where()}"] * pictures)
        if not filled:
            note.ok, note.reason = False, EMPTY_TABLE

    def blocks(parent) -> None:
        nonlocal heading
        for child in parent.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                para = Paragraph(child, doc)
                text = _clean(para.text)
                report.figures.extend([f"picture {where()}"] * len(child.xpath(PICTURE_XPATH)))
                add_row(text)
                if text and (para.style.name or "").startswith("Heading"):
                    heading = text
            elif tag == "tbl":
                table(child)
            elif tag == "sdt":   # content control: read what it holds
                for content in child.iterchildren():
                    if content.tag.endswith("}sdtContent"):
                        blocks(content)

    blocks(doc.element.body)
    if not rows:
        raise ConversionError(NO_TEXT)
    return rows, report


def _shape_type(shape):
    """python-pptx's shape type, or None for shapes it cannot classify (it raises for some)."""
    try:
        return shape.shape_type
    except NotImplementedError:
        return None


def _slide_shapes(shapes) -> list:
    """Shapes top to bottom, then left to right, with group shapes flattened."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    flat = []
    for shape in shapes:
        if _shape_type(shape) == MSO_SHAPE_TYPE.GROUP:
            flat.extend(_slide_shapes(shape.shapes))
        else:
            flat.append(shape)
    return sorted(flat, key=lambda s: (s.top or 0, s.left or 0))


def pptx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    """Slide by slide: text-box paragraphs and table rows; speaker notes left out.
    Pictures (also in placeholders), charts and other graphics (diagrams) are listed."""
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.shapes.graphfrm import GraphicFrame
    _check_unzipped(data)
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
            elif _shape_type(shape) == MSO_SHAPE_TYPE.PICTURE or hasattr(type(shape), "image"):
                report.figures.append(f"picture on slide {n}")
            elif isinstance(shape, GraphicFrame) and not shape.has_table:
                report.figures.append(f"diagram on slide {n}")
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
    try:
        return readers[ext](data)
    except ConversionError:
        raise
    except Exception as exc:   # noqa: BLE001 — never let a library error on an untrusted file become a 500
        kind = {".pdf": "PDF", ".docx": "Word", ".pptx": "PowerPoint"}[ext]
        raise ConversionError(f"This file could not be read as {kind}: {exc}") from None


def pdf_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    pages = _pdf_pages(data)
    report = DocumentReport(kind="pdf", pages=len(pages))
    report.tables = _table_notes(pages, *_pdf_tables(data, pages))
    rows: list[Row] = []
    for n, lines in enumerate(pages, start=1):
        if sum(len(line.replace(" ", "")) for line in lines) < MIN_PAGE_CHARS:
            report.no_text_pages.append(n)
        for line in lines:
            rows.append(Row(number=len(rows) + 1, text=line))
    if not pages or len(report.no_text_pages) == len(pages):
        raise ConversionError(NO_TEXT)
    return rows, report
