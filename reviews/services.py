"""Glue between the web app and the translator app (all parsing and translation lives there)."""
from __future__ import annotations

import csv
import datetime
import hashlib
import re
import io

from django.db import transaction

from translator.build_requirements import segment
from translator.records import Row
from translator.patterns import load_patterns
from translator.profile import load_profile
from translator.review import to_review_records
from translator.knowledge import classify_all, heading_map, load_knowledge
from translator.paths import PROFILES_DIR, SHARED_PATTERNS
from translator.translate import PatternTranslator
from reviews.models import DefinitionsVersion, Profile, ProfileRevision, Requirement, SourceRow, Specification


class UploadError(Exception):
    """A problem with an uploaded specification, worded for the user."""


def _sha(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ensure_seeded() -> None:
    """First use: every translator/data/profiles/*.yaml becomes a profile at Rev -."""
    if Profile.objects.exists():
        return
    with transaction.atomic():
        for path in sorted(PROFILES_DIR.glob("*.yaml")):
            text = path.read_text(encoding="utf-8")
            prof = load_profile(path)
            profile = Profile.objects.create(name=prof.name)
            ProfileRevision.objects.create(profile=profile, rev="-", settings_yaml=text, sha256=_sha(text),
                                           changed_by="initial import", reason=f"Imported from translator/data/profiles/{path.name}")


def current_definitions() -> DefinitionsVersion:
    """The definitions in use: the latest recorded copy, recording the file again when it changed."""
    from translator.knowledge import DEFAULT_KB
    data = DEFAULT_KB.read_bytes()
    latest = DefinitionsVersion.objects.order_by("-loaded_at", "-pk").first()
    sha = hashlib.sha256(data).hexdigest()
    if latest is not None and latest.sha256 == sha:
        return latest
    existing = DefinitionsVersion.objects.filter(sha256=sha).first()
    if existing is not None:
        return existing
    kb = load_knowledge(DEFAULT_KB)
    return DefinitionsVersion.objects.create(version=kb.version, content=data.decode("utf-8"), sha256=sha,
                                             loaded_by="definitions file")


def available_profiles() -> list[str]:
    ensure_seeded()
    names = sorted(Profile.objects.values_list("name", flat=True))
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


def read_document(data: bytes, file_name: str) -> tuple[list[Row], str, bytes | None, dict]:
    """Rows, kind, original bytes (None for CSV) and report (empty for CSV) of an uploaded file."""
    from translator.documents import ConversionError, convert_document
    if file_name.lower().endswith(".csv"):
        return read_upload(data, file_name), "csv", None, {}
    try:
        rows, report = convert_document(data, file_name)
    except ConversionError as exc:
        raise UploadError(str(exc)) from None
    return rows, report.kind, data, report.model_dump()


def import_spec(name: str, data: bytes, file_name: str, profile_name: str,
                document_type: str = "Specification") -> Specification:
    name = name.strip()
    if Specification.objects.filter(name=name).exists():
        raise UploadError(f"A specification named {name!r} already exists")
    if profile_name not in available_profiles():
        raise UploadError(f"Unknown profile {profile_name!r}")
    rows, kind, original, report = read_document(data, file_name)
    return _translate_into(name, rows, file_name, Profile.objects.get(name=profile_name).latest, document_type,
                           source_kind=kind, source_file=original, document_report=report)


def _translate_into(name: str, rows: list[Row], file_name: str, revision: ProfileRevision, document_type: str,
                    retranslated_from: Specification | None = None, source_kind: str = "csv",
                    source_file: bytes | None = None, document_report: dict | None = None) -> Specification:
    """Translate rows with a profile revision and the current definitions into a new upload."""
    profile_name = revision.profile.name
    definitions = current_definitions()
    try:
        profile = revision.settings()
        kb = profile.knowledge(definitions.knowledge())
    except ValueError as exc:
        raise UploadError(f"Profile {profile_name!r}: {exc}") from None
    seg = segment(rows, profile)
    classes = classify_all(seg.requirements, kb, profile.document_kind, heading_map(seg.headings))
    try:
        patterns = load_patterns(profile.patterns_path, SHARED_PATTERNS)
    except (OSError, ValueError) as exc:
        raise UploadError(f"Profile {profile_name!r}: patterns file: {exc}") from None
    translator = PatternTranslator(patterns, kb=kb)
    translations = [translator.translate(r, c) for r, c in zip(seg.requirements, classes)]
    records = to_review_records(seg.requirements, translations, document_type=document_type,
                                kb_version=kb.version)
    assigned = {n for r in seg.requirements for n in r.rows}

    with transaction.atomic():
        spec = Specification.objects.create(name=name, profile=profile_name, file_name=file_name,
                                            document_type=document_type, kb_version=kb.version,
                                            kb_sha256=definitions.sha256, profile_revision=revision,
                                            definitions=definitions, retranslated_from=retranslated_from,
                                            source_kind=source_kind, source_file=source_file,
                                            document_report=document_report or {})
        SourceRow.objects.bulk_create(
            SourceRow(spec=spec, number=r.number, text=r.text, assigned=r.number in assigned) for r in rows)
        Requirement.objects.bulk_create(
            Requirement(spec=spec, order=i, req_id=rec.req_id, title=rec.title[:500],
                        source_rows=rec.source_rows, source_text=rec.source_text, area=rec.area,
                        type=rec.type, translated_by=rec.translated_by, categories=rec.categories,
                        code=rec.code, status=rec.status, strength=t.strength, deliverable=t.deliverable,
                        flags="\n".join(t.flags), kc_suggestion=t.kc_suggestion[:300],
                        auto_type=rec.type, auto_translated_by=rec.translated_by, auto_code=rec.code)
            for i, (rec, t) in enumerate(zip(records, translations)))
    return spec


# --- Re-translate --------------------------------------------------------------------------

CARRIED = ("code", "type", "translated_by", "status", "reviewed_by", "reviewed_date", "approved_by",
           "approved_date", "applicability", "na_justification", "key_characteristic", "kc_note", "kc_owner",
           "deliverable", "notes", "categories")


def default_retranslate_name(spec: Specification) -> str:
    latest = Profile.objects.get(name=spec.profile).latest
    base = f"{spec.name} (Rev {latest.label})"
    name, n = base, 1
    while Specification.objects.filter(name=name).exists():
        n += 1
        name = f"{base} {n}"
    return name


def retranslate(spec: Specification, new_name: str) -> Specification:
    """A new upload from the same rows with the profile's latest revision.

    A requirement whose source text and automatic translation are unchanged carries over every
    decision and its tests; any other is Draft with the reason in carry_note. The old upload is
    only read."""
    new_name = new_name.strip()
    if not new_name:
        raise UploadError("Give the new upload a name")
    if Specification.objects.filter(name=new_name).exists():
        raise UploadError(f"A specification named {new_name!r} already exists")
    from reviews.models import TestCase as ReqTest
    rows = [Row(number=r.number, text=r.text) for r in spec.rows.order_by("number")]
    latest = Profile.objects.get(name=spec.profile).latest
    with transaction.atomic():
        new = _translate_into(new_name, rows, spec.file_name, latest, spec.document_type, retranslated_from=spec,
                              source_kind=spec.source_kind,
                              source_file=bytes(spec.source_file) if spec.source_file is not None else None,
                              document_report=spec.document_report)
        old = {r.req_id: r for r in spec.requirements.prefetch_related("tests")}
        for req in new.requirements.all():
            prev = old.get(req.req_id)
            if prev is None:
                req.carry_note = "new requirement"
            elif prev.source_text != req.source_text:
                req.carry_note = "text changed"
            elif (prev.auto_type, prev.auto_translated_by, prev.auto_code, prev.flags, prev.strength) != (
                    req.auto_type, req.auto_translated_by, req.auto_code, req.flags, req.strength):
                req.carry_note = "translation changed"
            else:
                for field in CARRIED:
                    setattr(req, field, getattr(prev, field))
                for t in prev.tests.all():
                    copy = ReqTest.objects.create(requirement=req, inputs=t.inputs, expected=t.expected,
                                                  actual=t.actual, detail=t.detail, code_snapshot=t.code_snapshot,
                                                  tested_by=t.tested_by)
                    ReqTest.objects.filter(pk=copy.pk).update(run_at=t.run_at)   # keep when it was run
            req.save()
    return new


def removed_requirements(spec: Specification) -> list[str]:
    """Requirement numbers of the upload it was re-translated from that this one no longer has."""
    if spec.retranslated_from is None:
        return []
    now = set(spec.requirements.values_list("req_id", flat=True))
    return [rid for rid in spec.retranslated_from.requirements.order_by("order").values_list("req_id", flat=True)
            if rid not in now]


def carry_counts(spec: Specification) -> dict:
    reqs = spec.requirements.all()
    return {"carried": reqs.filter(carry_note="").count(), "review": reqs.exclude(carry_note="").count()}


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


KC_NEEDS_NOTE = "Key characteristic needs a KC note and a KC owner"
ENGINEER = {"Engineer", "Both"}
QUALITY = {"Quality", "Both"}


def signoff_problems(req: Requirement, status: str, reviewed_by: str, approved_by: str,
                     key_characteristic: bool = False, kc_note: str = "", kc_owner: str = "") -> list[str]:
    """Why a requirement may not get this status; empty list means allowed."""
    from translator.evaluate import is_runnable
    from translator.review import INDEPENDENCE, RECOMMENDATION_NOT_ADOPTED, same_person

    if status not in ("Reviewed", "Approved"):
        return []
    problems = []
    if not reviewed_by.strip():
        problems.append("Reviewed by is required")
    if status == "Approved" and not approved_by.strip():
        problems.append("Approved by is required")
    if status == "Approved" and approved_by.strip() and same_person(approved_by, reviewed_by):
        problems.append(INDEPENDENCE)
    for name, roles in ((reviewed_by, ENGINEER), (approved_by if status == "Approved" else "", QUALITY)):
        problem = people_problem(name, roles)
        if problem:
            problems.append(problem)
    if key_characteristic and not (kc_note.strip() and kc_owner.strip()):
        problems.append(KC_NEEDS_NOTE)
    if (status == "Approved" and req.type == "Recommendation" and req.applicability != "Not applicable"
            and req.code.strip().startswith("manual(")):
        problems.append(RECOMMENDATION_NOT_ADOPTED)
    if is_runnable(req.code):
        has_pass, has_fail = req.test_evidence()
        if not has_pass:
            problems.append("Needs a current test expected to pass that passed")
        if not has_fail:
            problems.append("Needs a current test expected to fail that failed")
    return problems


def spec_knowledge(spec: Specification):
    """The knowledge base as this spec was translated with (its profile revision's words applied)."""
    kb = spec.definitions.knowledge() if spec.definitions else load_knowledge()
    if spec.profile_revision is None:
        return kb
    try:
        return spec.profile_revision.settings().knowledge(kb)
    except ValueError:
        return kb


def approve_informational(spec: Specification, approved_by: str, ids: list[str]) -> tuple[list[str], list[str]]:
    """Approve the listed Reviewed Informational items whose reviewer is someone else.

    Only ids that were listed on the page and are still eligible are approved.
    Returns (approved ids, skipped ids: same person as the reviewer)."""
    from translator.review import same_person

    approved, skipped = [], []
    today = datetime.date.today()
    for req in eligible_informational(spec).filter(req_id__in=ids):
        if same_person(approved_by, req.reviewed_by):
            skipped.append(req.req_id)
            continue
        req.status, req.approved_by, req.approved_date = "Approved", approved_by.strip(), today
        req.save(update_fields=["status", "approved_by", "approved_date"])
        approved.append(req.req_id)
    return approved, skipped


def eligible_informational(spec: Specification):
    """Reviewed Informational items with nothing to read: Not applicable decisions (their
    justification) and flagged items are approved one at a time."""
    return (spec.requirements.filter(type="Informational", status="Reviewed", applicability="Applicable", flags="")
            .order_by("order"))


def code_hash(code: str) -> str:
    """Fingerprint of the code a page was showing, so stale forms can be refused."""
    import hashlib

    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:16]


def code_problems(req_id: str, code: str) -> list[str]:
    from translator.records import ReviewRecord
    from translator.review import check_review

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
    if req.applicability == "Not applicable":
        info = "Code saved. The requirement was Not applicable; it is Applicable again and back to Draft."
        req.applicability = "Applicable"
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


# --- People ------------------------------------------------------------------------------

NOT_IN_PEOPLE = "not in the people list — add them in Admin"
ROLE_WORDS = {frozenset({"Engineer", "Both"}): "an Engineer", frozenset({"Quality", "Both"}): "Quality"}


def find_person(name: str):
    from translator.review import same_person
    from reviews.models import Person
    return next((p for p in Person.objects.filter(active=True) if same_person(p.name, name)), None)


def people_problem(name: str, roles: set[str]) -> str | None:
    """Why `name` may not sign in one of `roles`; None when allowed (or when the people list is empty)."""
    from reviews.models import Person
    if not name.strip() or not Person.objects.filter(active=True).exists():
        return None
    person = find_person(name)
    if person is None:
        return f"{name.strip()} is {NOT_IN_PEOPLE}"
    if person.role not in roles:
        return f"{person.name} is not {ROLE_WORDS.get(frozenset(roles), ' or '.join(sorted(roles)))}"
    return None


def person_name(name: str) -> str:
    """The people list's spelling of `name` (or the trimmed name when not listed)."""
    person = find_person(name)
    return person.name if person else " ".join(name.split())


# --- Profile revisions -------------------------------------------------------------------

class ProfileConflict(Exception):
    """The profile got a newer revision after the editing page was opened."""


class NoChanges(Exception):
    """The settings equal the latest revision's."""


def save_profile_revision(name: str, yaml_text: str, changed_by: str, reason: str,
                          base_rev: str | None, create: bool) -> ProfileRevision:
    """Create a profile at Rev - (create=True) or add the next revision to it."""
    from translator.profile import next_revision, profile_from_yaml
    new = profile_from_yaml(yaml_text, PROFILES_DIR)
    with transaction.atomic():
        if create:
            profile = Profile.objects.create(name=name)
            rev = "-"
        else:
            profile = Profile.objects.select_for_update().get(name=name)
            latest = profile.latest
            if base_rev is not None and base_rev != latest.rev:
                raise ProfileConflict(f"Rev {latest.label} was saved by {latest.changed_by} on "
                                      f"{latest.created_at:%Y-%m-%d %H:%M} after you opened this page. "
                                      "Nothing was saved; open the profile again and repeat your change.")
            if new.model_dump() == latest.settings().model_dump():
                raise NoChanges("No setting changed; nothing saved.")
            rev = next_revision(latest.rev)
        return ProfileRevision.objects.create(profile=profile, rev=rev, settings_yaml=yaml_text, sha256=_sha(yaml_text),
                                              changed_by=person_name(changed_by), reason=reason)


# --- Trying profile settings on a sample -------------------------------------------------

def suggest_settings(rows, name: str) -> dict:
    """The settings --suggest-profile proposes for these rows (only the keys it sets)."""
    import yaml
    from translator.suggest import suggest_profile
    out = yaml.safe_load(suggest_profile(rows, name or "draft")) or {}
    out.pop("name", None)
    return out


def try_profile(profile, rows) -> dict:
    """What a profile finds in sample rows, translated with the current definitions; nothing saved."""
    seg = segment(rows, profile)
    kb = profile.knowledge(current_definitions().knowledge())
    classes = classify_all(seg.requirements, kb, profile.document_kind, heading_map(seg.headings))
    by_strength: dict[str, int] = {}
    for c in classes:
        by_strength[c.strength] = by_strength.get(c.strength, 0) + 1
    return {"requirements": len(seg.requirements),
            "first": [(r.req_id, r.title) for r in seg.requirements[:20]],
            "unassigned": len(seg.unassigned), "headings": len(seg.headings),
            "by_strength": dict(sorted(by_strength.items())), "mode_used": seg.mode_used,
            "rows": len(rows)}
