"""Glue between the web app and reqtool (all parsing and translation lives there)."""
from __future__ import annotations

import csv
import re
import io

from django.conf import settings
from django.db import transaction

from reqtool.build_requirements import segment
from reqtool.models import Row
from reqtool.patterns import load_patterns
from reqtool.profile import load_profile
from reqtool.review import to_review_records
from reqtool.knowledge import classify_all, heading_map, load_knowledge
from reqtool.translate import PatternTranslator
from reviews.models import Requirement, SourceRow, Specification

PROFILES_DIR = settings.REPO_ROOT / "profiles"
SHARED_PATTERNS = settings.REPO_ROOT / "patterns" / "shared.yaml"


class UploadError(Exception):
    """A problem with an uploaded specification, worded for the user."""


def available_profiles() -> list[str]:
    names = sorted(p.stem for p in PROFILES_DIR.glob("*.yaml"))
    if "generic" in names:
        names.remove("generic")
        names.insert(0, "generic")
    return names


def read_upload(data: bytes, file_name: str) -> list[Row]:
    if not file_name.lower().endswith(".csv"):
        raise UploadError("The file must be a .csv file")
    if b"\x00" in data:
        raise UploadError("This file is not a text CSV (it contains binary data)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError:
            raise UploadError("This file is not a text CSV (unreadable characters)") from None
    rows: list[Row] = []
    reader = csv.reader(io.StringIO(text))
    try:
        for cells in reader:
            line = reader.line_num
            if not cells or all(not c.strip() for c in cells):
                continue
            if len(cells) < 2:
                raise UploadError(f"Line {line}: expected two columns (row number, text)")
            number_cell, body = cells[0].strip(), cells[1].strip()
            try:
                number = int(number_cell)
            except ValueError:
                if line == 1:
                    continue  # header
                raise UploadError(f"Line {line}: row number {number_cell!r} is not a whole number") from None
            if body:
                rows.append(Row(number=number, text=body))
    except csv.Error as exc:
        raise UploadError(f"This file is not a text CSV ({exc})") from None
    if not rows:
        raise UploadError("The file has no rows with text")
    return rows


def import_spec(name: str, data: bytes, file_name: str, profile_name: str,
                document_type: str = "Specification") -> Specification:
    name = name.strip()
    if Specification.objects.filter(name=name).exists():
        raise UploadError(f"A specification named {name!r} already exists")
    if profile_name not in available_profiles():
        raise UploadError(f"Unknown profile {profile_name!r}")
    rows = read_upload(data, file_name)
    profile = load_profile(PROFILES_DIR / f"{profile_name}.yaml")
    seg = segment(rows, profile)
    kb = profile.knowledge(load_knowledge())
    classes = classify_all(seg.requirements, kb, profile.document_kind, heading_map(seg.headings))
    translator = PatternTranslator(load_patterns(profile.patterns_path, SHARED_PATTERNS), kb=kb)
    translations = [translator.translate(r, c) for r, c in zip(seg.requirements, classes)]
    records = to_review_records(seg.requirements, translations, document_type=document_type,
                                kb_version=kb.version)
    assigned = {n for r in seg.requirements for n in r.rows}

    with transaction.atomic():
        spec = Specification.objects.create(name=name, profile=profile_name, file_name=file_name,
                                            document_type=document_type, kb_version=kb.version,
                                            kb_sha256=kb.sha256)
        SourceRow.objects.bulk_create(
            SourceRow(spec=spec, number=r.number, text=r.text, assigned=r.number in assigned) for r in rows)
        Requirement.objects.bulk_create(
            Requirement(spec=spec, order=i, req_id=rec.req_id, title=rec.title[:500],
                        source_rows=rec.source_rows, source_text=rec.source_text, area=rec.area,
                        type=rec.type, translated_by=rec.translated_by, categories=rec.categories,
                        code=rec.code, status=rec.status, strength=t.strength, deliverable=t.deliverable,
                        flags="\n".join(t.flags), kc_suggestion=t.kc_suggestion[:300])
            for i, (rec, t) in enumerate(zip(records, translations)))
    return spec


TABLE_REF = re.compile(r"\bTABLE [A-Z]+-[IVXLC\d]+")
AREA_ORDER = ["Parts list", "Material selection", "Prohibited materials", "Design requirements", "Other"]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def spec_summary(spec: Specification) -> dict:
    reqs = list(spec.requirements.all())
    rows = spec.rows.count()
    unassigned = spec.rows.filter(assigned=False).count()
    translated = sum(r.type in ("Data check", "Evidence") for r in reqs)
    not_applicable = sum(r.applicability == "Not applicable" for r in reqs)
    manual = sum(r.type == "Needs manual translation" for r in reqs)
    partial = sum("+PARTIAL" in r.translated_by for r in reqs)
    tables = sum(bool(TABLE_REF.search(r.source_text)) for r in reqs)

    by_area = []
    for area in AREA_ORDER + sorted({r.area for r in reqs} - set(AREA_ORDER)):
        group = [r for r in reqs if r.area == area]
        if not group:
            continue
        data = sum(r.type == "Data check" for r in group)
        evidence = sum(r.type == "Evidence" for r in group)
        by_area.append({"area": area, "total": len(group), "data_check": data, "evidence": evidence,
                        "needs_manual": sum(r.type == "Needs manual translation" for r in group),
                        "pct_translated": round((data + evidence) / len(group) * 100, 1)})

    status_counts = {s: 0 for s in ("Draft", "Reviewed", "Approved", "Rejected")}
    for r in reqs:
        status_counts[r.status] = status_counts.get(r.status, 0) + 1

    notes = []
    if unassigned:
        notes.append(f"{_plural(unassigned, 'row is', 'rows are')} not assigned to any requirement "
                     "(page headers, tables or text outside numbered sections). Check them.")
    if tables:
        notes.append(f"{_plural(tables, 'requirement refers', 'requirements refer')} to tables (TABLE …). "
                     "Table values are not translated; enter them when testing or translate by hand.")
    if partial:
        notes.append(f"{_plural(partial, 'translation is', 'translations are')} partial: some 'shall' "
                     "sentences in the requirement were not translated.")
    if manual:
        notes.append(f"{_plural(manual, 'requirement needs', 'requirements need')} manual translation "
                     "(no pattern matched).")
    by_strength: dict[str, int] = {}
    by_deliverable: dict[str, int] = {}
    for r in reqs:
        by_strength[r.strength or "not classified"] = by_strength.get(r.strength or "not classified", 0) + 1
        by_deliverable[r.deliverable or "Other"] = by_deliverable.get(r.deliverable or "Other", 0) + 1
    quality = {"by_strength": by_strength, "by_deliverable": dict(sorted(by_deliverable.items())),
               "kc_count": sum(r.key_characteristic for r in reqs),
               "na_count": sum(r.applicability == "Not applicable" for r in reqs),
               "flagged": sum(bool(r.flags.strip()) for r in reqs),
               "kb_version": spec.kb_version, "kb_sha256": spec.kb_sha256}
    return {**quality, "rows": rows, "requirements": len(reqs), "translated": translated, "manual": manual, "not_applicable": not_applicable,
            "partial": partial, "unassigned": unassigned, "tables": tables, "by_area": by_area,
            "status_counts": status_counts,
            "pct_translated": round(translated / len(reqs) * 100, 1) if reqs else 0.0,
            "auto_notes": notes}


def signoff_problems(req: Requirement, status: str, reviewed_by: str, approved_by: str) -> list[str]:
    """Why a requirement may not get this status; empty list means allowed."""
    from reqtool.evaluate import is_runnable

    if status not in ("Reviewed", "Approved"):
        return []
    problems = []
    if not reviewed_by.strip():
        problems.append("Reviewed by is required")
    if status == "Approved" and not approved_by.strip():
        problems.append("Approved by is required")
    if is_runnable(req.code):
        has_pass, has_fail = req.test_evidence()
        if not has_pass:
            problems.append("Needs a current test expected to pass that passed")
        if not has_fail:
            problems.append("Needs a current test expected to fail that failed")
    return problems


def code_hash(code: str) -> str:
    """Fingerprint of the code a page was showing, so stale forms can be refused."""
    import hashlib

    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]


def code_problems(req_id: str, code: str) -> list[str]:
    from reqtool.models import ReviewRecord
    from reqtool.review import check_review

    prefix = f"{req_id}: "
    return [m[len(prefix):] if m.startswith(prefix) else m
            for m in check_review([ReviewRecord(req_id=req_id, code=code, status="Draft")])]


def save_code(req: Requirement, code: str) -> tuple[list[str], str | None]:
    """Save new code. Returns (problems, info message). Nothing is saved when there are problems."""
    code = code.replace("\r\n", "\n").strip()
    problems = code_problems(req.req_id, code)
    if problems:
        return problems, None
    if code == req.code:
        return [], "Code unchanged."
    info = "Code saved. Earlier tests are now stale; run them again."
    if req.status == "Not applicable":
        info = "Code saved. The requirement was Not applicable; status set back to Draft."
        req.status = "Draft"
        if req.type == "Informational":
            req.type = "Needs manual translation"
    elif req.status in ("Reviewed", "Approved"):
        info = (f"Code changed: status set back to Draft (was {req.status}); "
                "earlier tests are now stale, run them again.")
        req.status = "Draft"
    req.code = code
    req.save()
    return [], info
