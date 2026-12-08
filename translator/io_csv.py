"""Reading and writing CSV files."""
from __future__ import annotations

import csv
import io
from pathlib import Path

from translator.records import LEGACY_REVIEW_COLUMNS, QUALITY_REVIEW_COLUMNS, REVIEW_COLUMNS, ReviewRecord, Row


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def read_rows(path: Path) -> list[Row]:
    """Read a customer's two-column (row number, text) CSV.

    Accepts UTF-8 (with or without BOM) or Windows-1252, skips a header line,
    ignores extra columns and rows with blank text.
    """
    text = _decode(Path(path).read_bytes())
    rows: list[Row] = []
    for line_no, cells in enumerate(csv.reader(io.StringIO(text)), start=1):
        if not cells or all(not c.strip() for c in cells):
            continue
        number_cell = cells[0].strip()
        body = cells[1].strip() if len(cells) > 1 else ""
        try:
            number = int(number_cell)
        except ValueError:
            if line_no == 1:
                continue  # header
            raise ValueError(
                f"{path}: line {line_no}: row number {number_cell!r} is not a whole number"
            ) from None
        if body:
            rows.append(Row(number=number, text=body))
    return rows


def write_review_csv(path: Path, records: list[ReviewRecord]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(REVIEW_COLUMNS)
        for rec in records:
            w.writerow([getattr(rec, c) for c in REVIEW_COLUMNS])


def read_review_csv(path: Path) -> list[ReviewRecord]:
    text = _decode(Path(path).read_bytes())
    reader = csv.reader(io.StringIO(text))
    header = next(reader, [])
    if header not in (REVIEW_COLUMNS, QUALITY_REVIEW_COLUMNS, LEGACY_REVIEW_COLUMNS):
        raise ValueError(f"{path}: columns {header} do not match the review columns {REVIEW_COLUMNS}")
    records = []
    for cells in reader:
        if not any(cells):
            continue
        cells = (cells + [""] * len(header))[: len(header)]
        records.append(ReviewRecord(**dict(zip(header, cells))))
    return records
