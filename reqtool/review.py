"""Review records: what the engineer reviews, and checks on a saved review."""
from __future__ import annotations

import ast

from reqtool.models import STATUSES, Requirement, ReviewRecord, Translation, format_rows
from reqtool.vocabulary import check_expression


def to_review_records(reqs: list[Requirement], translations: list[Translation]) -> list[ReviewRecord]:
    by_id = {t.req_id: t for t in translations}
    records = []
    for r in reqs:
        t = by_id[r.req_id]
        lines = [f"{row.number}: {row.text}" for row in r.lines + r.rationale]
        if r.id_row is not None:
            lines.insert(0, f"{r.id_row}: {r.req_id} {r.title}.")
        source = "\n".join(lines)
        records.append(ReviewRecord(
            req_id=r.req_id, title=r.title, source_rows=format_rows(r.rows), source_text=source,
            area=r.area, type=t.type, translated_by=t.translated_by, code=t.code,
        ))
    return records


def _code_problems(code: str) -> list[str]:
    try:
        tree = ast.parse(code, mode="eval")
    except SyntaxError as exc:
        return [f"code is not valid Python syntax ({exc.msg}, line {exc.lineno})"]
    call = tree.body
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) \
            or call.func.id not in ("rule", "evidence", "manual"):
        return ["code must be a rule(...), evidence(...) or manual(...) call"]
    if call.func.id == "manual":
        return []
    problems = []
    if call.func.id == "rule" and not any(kw.arg == "fail_if" for kw in call.keywords):
        problems.append("rule(...) needs a fail_if = <condition> keyword (the condition that makes a design fail)")
    for kw in call.keywords:
        problems += [f"{kw.arg}: {e}" for e in check_expression(ast.unparse(kw.value))]
    return problems


def check_review(records: list[ReviewRecord], current: list[ReviewRecord] | None = None) -> list[str]:
    """Problems in a saved review. With `current` (a fresh run's records), also flag
    sign-offs given against requirement text that has since changed."""
    messages: list[str] = []
    now = {r.req_id: r for r in current} if current is not None else None
    for rec in records:
        if rec.status == "Not applicable" and not rec.code.strip():
            problems = []  # engineer judged the requirement not applicable; no code
        else:
            problems = _code_problems(rec.code)
        if rec.status not in STATUSES:
            problems.append(f"status {rec.status!r} is not one of {', '.join(STATUSES)}")
        if rec.status in ("Reviewed", "Not applicable") and not rec.reviewed_by.strip():
            problems.append("status {rec.status} but Reviewed by is empty")
        if rec.status == "Approved" and not rec.approved_by.strip():
            problems.append("status Approved but Approved by is empty")
        if now is not None:
            fresh = now.get(rec.req_id)
            if fresh is None:
                problems.append("not in the current requirement list")
            elif fresh.source_text != rec.source_text and rec.status in ("Reviewed", "Approved"):
                problems.append(f"source text changed since it was marked {rec.status}; review it again")
        messages += [f"{rec.req_id}: {p}" for p in problems]
    return messages
