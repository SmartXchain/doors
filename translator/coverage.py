"""Coverage report: how much the patterns translated, per area and pattern."""
from __future__ import annotations

import csv
from pathlib import Path

from translator.records import AREAS, Requirement, Translation

COLUMNS = ["area", "total", "data_check", "evidence", "needs_manual", "recommendation", "informational",
           "pct_translated"]


def _row(area: str, types: list[str]) -> dict:
    total = len(types)
    data = types.count("Data check")
    evidence = types.count("Evidence")
    manual = types.count("Needs manual translation")
    recommendation = types.count("Recommendation")
    informational = types.count("Informational")
    to_translate = data + evidence + manual   # mandatory requirements
    pct = round((data + evidence) / to_translate * 100, 1) if to_translate else 0.0
    return {"area": area, "total": total, "data_check": data, "evidence": evidence,
            "needs_manual": manual, "recommendation": recommendation, "informational": informational,
            "pct_translated": pct}


def coverage_table(reqs: list[Requirement], translations: list[Translation]) -> list[dict]:
    type_by_id = {t.req_id: t.type for t in translations}
    known = AREAS + sorted({r.area for r in reqs} - set(AREAS))
    table = []
    for area in known:
        types = [type_by_id[r.req_id] for r in reqs if r.area == area]
        if types:
            table.append(_row(area, types))
    table.append(_row("All", [type_by_id[r.req_id] for r in reqs]))
    return table


def pattern_counts(translations: list[Translation]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for t in translations:
        counts[t.translated_by] = counts.get(t.translated_by, 0) + 1
    return dict(sorted(counts.items()))


def write_coverage_csv(path: Path, table: list[dict], counts: dict[str, int]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for row in table:
            w.writerow([row[c] for c in COLUMNS])
        w.writerow([])
        w.writerow(["pattern", "count"])
        for name, n in counts.items():
            w.writerow([name, n])


def _line(row: dict) -> str:
    return (f"{row['area']}: {row['total']} requirements, {row['pct_translated']}% translated "
            f"({row['data_check']} data check, {row['evidence']} evidence, "
            f"{row['needs_manual']} need manual translation, {row['recommendation']} recommendation, "
            f"{row['informational']} informational)")


def coverage_summary(table: list[dict], counts: dict[str, int]) -> str:
    lines = [_line(table[-1])] + ["  " + _line(r) for r in table[:-1]]
    lines.append("  Patterns: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return "\n".join(lines)
