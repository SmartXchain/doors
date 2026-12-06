"""Turn customer documents (PDF, Word, PowerPoint) into row-number / text rows.

Pure functions: bytes in, rows and a report out. Nothing here reaches the network.
"""
from __future__ import annotations

import io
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


def pdf_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]:
    pages = _pdf_pages(data)
    report = DocumentReport(kind="pdf", pages=len(pages))
    rows: list[Row] = []
    for n, lines in enumerate(pages, start=1):
        if sum(len(line.replace(" ", "")) for line in lines) < MIN_PAGE_CHARS:
            report.no_text_pages.append(n)
        for line in lines:
            rows.append(Row(number=len(rows) + 1, text=line))
    if not pages or len(report.no_text_pages) == len(pages):
        raise ConversionError(NO_TEXT)
    return rows, report
