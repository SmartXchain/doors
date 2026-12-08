"""Review records: what the engineer reviews, and checks on a saved review."""
from __future__ import annotations

import ast

from translator.records import APPLICABILITY, STATUSES, Requirement, ReviewRecord, Translation, format_rows
from translator.vocabulary import check_expression


INDEPENDENCE = "Approved by must be a different person from Reviewed by (independent approval)"
NA_JUSTIFICATION = "Not applicable needs a justification"
RECOMMENDATION_NOT_ADOPTED = ("a Recommendation must be adopted (rule or evidence code) or marked "
                              "Not applicable before approval")


def same_person(a: str, b: str) -> bool:
    return " ".join(a.split()).lower() == " ".join(b.split()).lower()


def to_review_records(reqs: list[Requirement], translations: list[Translation],
                      document_type: str = "Specification", kb_version: int | str = "",
                      profile: str = "", profile_rev: str = "", data_version: str = "") -> list[ReviewRecord]:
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
            document_type=document_type, strength=t.strength, deliverable=t.deliverable,
            flags="; ".join(t.flags), kb_version=str(kb_version),
            profile=profile, profile_rev=profile_rev, data_version=data_version,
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
        not_applicable = rec.applicability == "Not applicable"
        if not rec.code.strip() and (rec.type == "Informational" or not_applicable):
            problems = []  # nothing to translate: informational text, or judged not applicable
        else:
            problems = _code_problems(rec.code)
        if rec.status not in STATUSES:
            problems.append(f"status {rec.status!r} is not one of {', '.join(STATUSES)}")
        if rec.applicability not in APPLICABILITY:
            problems.append(f"applicability {rec.applicability!r} is not one of {', '.join(APPLICABILITY)}")
        if not_applicable and not rec.na_justification.strip():
            problems.append(NA_JUSTIFICATION)
        if rec.status == "Reviewed" and not rec.reviewed_by.strip():
            problems.append("status Reviewed but Reviewed by is empty")
        if rec.status == "Approved" and not rec.approved_by.strip():
            problems.append("status Approved but Approved by is empty")
        if rec.status == "Approved" and rec.approved_by.strip() and same_person(rec.approved_by, rec.reviewed_by):
            problems.append(INDEPENDENCE)
        if (rec.status == "Approved" and rec.type == "Recommendation" and not not_applicable
                and rec.code.strip().startswith("manual(")):
            problems.append(RECOMMENDATION_NOT_ADOPTED)
        if now is not None:
            fresh = now.get(rec.req_id)
            if fresh is None:
                problems.append("not in the current requirement list")
            elif fresh.source_text != rec.source_text and rec.status in ("Reviewed", "Approved"):
                problems.append(f"source text changed since it was marked {rec.status}; review it again")
        messages += [f"{rec.req_id}: {p}" for p in problems]
    return messages
