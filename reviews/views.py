import csv
import datetime
import io
import json
import re

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.utils.http import content_disposition_header
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from translator.evaluate import evaluate, inputs_for, is_runnable
from translator.records import AREAS, REVIEW_COLUMNS, STATUSES, TYPES
from reviews.forms import CodeForm, NotesForm, SignoffForm, UploadForm
from reviews.models import Requirement, Specification
from reviews.models import TestCase as Case
from reviews.services import (ENGINEER, QUALITY, UploadError, carry_counts, removed_requirements, people_problem, person_name, approve_informational, available_profiles, current_definitions, spec_knowledge, code_hash, eligible_informational, import_spec, save_code, signoff_problems,
                              spec_summary)


LISTS = {
    "spec": {"type": "Specification", "label": "Specifications", "url_name": "spec_list"},
    "tdp": {"type": "Technical data package", "label": "Data packages", "url_name": "tdp_list"},
}


def home(request):
    from reviews.models import Requirement
    reqs = Requirement.objects.all()
    overview = {
        "specifications": Specification.objects.filter(document_type="Specification").count(),
        "data_packages": Specification.objects.filter(document_type="Technical data package").count(),
        "draft": reqs.filter(status="Draft").count(),
        "reviewed": reqs.filter(status="Reviewed").count(),
        "approved": reqs.filter(status="Approved").count(),
    }
    recent = Specification.objects.order_by("-uploaded_at")[:8]
    return render(request, "reviews/home.html", {"overview": overview, "recent": recent})


def _upload_list(request, key):
    meta = LISTS[key]
    items = [{"spec": s, "summary": spec_summary(s)}
             for s in Specification.objects.filter(document_type=meta["type"]).defer("source_file")]
    return render(request, "reviews/upload_list.html", {"items": items, "list": meta, "key": key})


OFFICE_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def original_file(request, pk):
    """The uploaded PDF (shown in the browser) or Word/PowerPoint file (downloaded)."""
    spec = get_object_or_404(Specification, pk=pk)
    if spec.source_kind == "csv" or spec.source_file is None:
        raise Http404("uploaded as CSV")
    if spec.source_kind == "pdf":
        response = HttpResponse(bytes(spec.source_file), content_type="application/pdf")
        response["Content-Disposition"] = content_disposition_header(False, spec.file_name)
    else:
        response = HttpResponse(bytes(spec.source_file), content_type=OFFICE_TYPES[spec.source_kind])
        response["Content-Disposition"] = content_disposition_header(True, spec.file_name)
    return response


def source_csv(request, pk):
    """The row-number / text CSV the uploaded file became (readable by Upload file and manage.py translate)."""
    spec = get_object_or_404(Specification, pk=pk)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Row", "Text"])
    for row in spec.rows.order_by("number"):
        writer.writerow([row.number, row.text])
    stem = spec.file_name.rsplit(".", 1)[0] or "upload"
    response = HttpResponse(buf.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = content_disposition_header(True, f"{stem}-source.csv")
    return response


def page_ranges(pages: list[int]) -> list[tuple[str, int]]:
    """[31, 32, 33, 34, 52] → [("31–34", 31), ("52", 52)]: label and the page a link opens."""
    out, start = [], None
    for i, p in enumerate(pages):
        if start is None:
            start = p
        if i + 1 == len(pages) or pages[i + 1] != p + 1:
            out.append((f"{start}–{p}" if p != start else str(p), start))
            start = None
    return out


def spec_list(request):
    return _upload_list(request, "spec")


def tdp_list(request):
    return _upload_list(request, "tdp")


def definitions(request):
    d = current_definitions()
    kb = d.knowledge()
    return render(request, "reviews/definitions.html",
                  {"defs": d, "raw": kb.raw, "strengths": _strength_rows(kb)})


def profile_list(request):
    from reviews.models import Profile
    from reviews.profiles import revision_diffs
    available_profiles()   # seeds on first use
    rows = []
    for p in Profile.objects.all():
        latest = p.latest
        try:
            settings = latest.settings()
        except ValueError:
            settings = None
        rows.append({"profile": p, "latest": latest, "settings": settings,
                     "uploads": Specification.objects.filter(profile_revision__profile=p).count(),
                     "diffs": revision_diffs(p)})
    return render(request, "reviews/profile_list.html", {"rows": rows})


def _profile_page(request, name, rev=None):
    from reviews.models import Profile
    from reviews.profiles import sections_for
    available_profiles()
    profile = get_object_or_404(Profile, name=name)
    latest = profile.latest
    revision = latest if rev is None else get_object_or_404(profile.revisions, rev=rev)
    revisions = [{"rev": r, "uploads": list(r.uploads.order_by("-uploaded_at"))}
                 for r in profile.revisions.order_by("-created_at", "-pk")]
    return render(request, "reviews/profile_detail.html", {
        "profile": profile, "revision": revision, "is_latest": revision.pk == latest.pk,
        "sections": sections_for(revision.settings()), "revisions": revisions})


def profile_detail(request, name):
    return _profile_page(request, name)


def profile_revision(request, name, rev):
    return _profile_page(request, name, rev)


def _profile_form_page(request, source_name: str, mode: str):
    """mode: "new" (from generic), "edit" (next revision) or "save-as" (new profile from this one)."""
    from reviews.models import Person, Profile
    from reviews.profile_forms import ProfileForm
    from reviews.profiles import SECTIONS
    from reviews.services import NoChanges, ProfileConflict, save_profile_revision
    available_profiles()
    source = get_object_or_404(Profile, name=source_name)
    latest = source.latest
    initial = ProfileForm.initial_from(latest.settings())
    if mode != "edit":
        initial["name"] = ""
    else:
        initial["base_rev"] = latest.rev
    kb = current_definitions().knowledge()
    action = request.POST.get("action", "save")
    base = latest.settings()
    form = ProfileForm(request.POST or None, request.FILES or None, initial=initial, with_name=mode != "edit",
                       kb=kb, action=action, base=base)
    trial = None
    if request.method == "POST" and action in ("suggest", "try"):
        from reviews.services import UploadError, read_upload, suggest_settings, try_profile
        f = request.FILES.get("sample")
        rows = None
        if f is None:
            form.add_error("sample", "Choose a sample CSV file")
        else:
            try:
                rows = read_upload(f.read(), f.name)
            except UploadError as exc:
                form.add_error("sample", str(exc))
        if rows is not None and action == "suggest":
            from translator.profile import Profile as ProfileSettings
            data = request.POST.copy()
            suggested = suggest_settings(rows, request.POST.get("name", ""))
            filled = ProfileForm.initial_from(ProfileSettings(name="draft", **suggested))
            for key in suggested:
                if key in filled:
                    data[key] = filled[key]
            form = ProfileForm(data, initial=initial, with_name=mode != "edit", kb=kb, action=action, base=base)
            messages.info(request, f"Suggested from {f.name}; check every box before saving.")
        elif rows is not None and form.is_valid():
            trial = try_profile(form.settings, rows)
            trial["file"] = f.name
    elif request.method == "POST" and form.is_valid():
        name = form.cleaned_data["name"] if mode != "edit" else source.name
        form.settings = form.settings.model_copy(update={"name": name})
        try:
            rev = save_profile_revision(name, form.to_yaml(), form.cleaned_data["changed_by"],
                                        form.cleaned_data["reason"],
                                        form.cleaned_data.get("base_rev") if mode == "edit" else None,
                                        create=mode != "edit")
        except (ProfileConflict, NoChanges) as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"Saved {name} Rev {rev.label}.")
            return redirect("profile_detail", name=name)
    fields = {f.name: f for f in form}
    sections = [{"title": title, "fields": [{"bf": fields[k], "label": label, "help": help_text, "example": example}
                                            for k, label, help_text, example in items if k in fields]}
                for title, items in SECTIONS]
    titles = {"new": "New profile", "edit": f"Edit {source.name}", "save-as": f"Save {source.name} as a new profile"}
    return render(request, "reviews/profile_form.html", {
        "form": form, "sections": sections, "mode": mode, "source": source, "latest": latest,
        "page_title": titles[mode], "people": Person.objects.filter(active=True), "trial": trial})


def retranslate_view(request, pk):
    from reviews.services import default_retranslate_name, retranslate
    from reviews.models import Profile
    spec = get_object_or_404(Specification, pk=pk)
    latest = get_object_or_404(Profile, name=spec.profile).latest
    error = None
    name = request.POST.get("name", "").strip() if request.method == "POST" else default_retranslate_name(spec)
    if request.method == "POST":
        try:
            new = retranslate(spec, name)
        except UploadError as exc:
            error = str(exc)
        else:
            counts = carry_counts(new)
            messages.success(request, f"Re-translated with {new.profile} Rev {latest.label}: {counts['carried']} "
                                      f"requirements carried over, {counts['review']} need review.")
            return redirect("spec_detail", pk=new.pk)
    return render(request, "reviews/retranslate_confirm.html",
                  {"spec": spec, "latest": latest, "name": name, "error": error})


def profile_new(request):
    return _profile_form_page(request, "generic", "new")


def profile_edit(request, name):
    return _profile_form_page(request, name, "edit")


def profile_save_as(request, name):
    return _profile_form_page(request, name, "save-as")


def profile_export(request, name, rev):
    from reviews.models import ProfileRevision
    from reviews.profiles import export_text
    r = get_object_or_404(ProfileRevision, profile__name=name, rev=rev)
    response = HttpResponse(export_text(r), content_type="text/yaml; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}-rev-{rev}.yaml"'
    return response


def upload(request):
    initial = {"document_type": LISTS[request.GET.get("type", "spec")]["type"]} if request.GET.get("type") in LISTS else {}
    form = UploadForm(request.POST or None, request.FILES or None, initial=initial)
    error = None
    if request.method == "POST" and form.is_valid():
        f = form.cleaned_data["file"]
        try:
            spec = import_spec(form.cleaned_data["name"], f.read(), f.name, form.cleaned_data["profile"],
                               form.cleaned_data["document_type"])
        except UploadError as exc:
            error = str(exc)
        else:
            messages.success(request, f"Uploaded {spec.name}: {spec.requirements.count()} requirements.")
            return redirect("spec_detail", pk=spec.pk)
    return render(request, "reviews/upload.html", {"form": form, "error": error})


def _strength_rows(kb):
    return [{"name": s.name, "meaning": s.meaning, "source": s.source, "terms": s.phrases + s.words}
            for s in kb.strengths]


def _kc_help() -> str:
    from translator.knowledge import load_knowledge
    return load_knowledge().raw.get("terms", {}).get("Key characteristic", {}).get("meaning", "")


def spec_detail(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    reqs = spec.requirements.all()
    f = {k: request.GET.get(k, "").strip() for k in ("q", "area", "type", "status", "strength", "kc")}
    if f["q"]:
        reqs = reqs.filter(Q(req_id__icontains=f["q"]) | Q(title__icontains=f["q"])
                           | Q(source_text__icontains=f["q"]) | Q(code__icontains=f["q"]))
    for key in ("area", "type", "status", "strength"):
        if f[key]:
            reqs = reqs.filter(**{key: f[key]})
    if f["kc"] in ("yes", "no"):
        reqs = reqs.filter(key_characteristic=f["kc"] == "yes")
    rows = []
    for r in reqs.prefetch_related("tests"):
        rows.append({"req": r, "evidence": r.test_evidence()})
    return render(request, "reviews/spec_detail.html", {
        "spec": spec, "summary": spec_summary(spec), "rows": rows, "filters": f,
        "strengths": _strength_rows(spec_knowledge(spec)),
        "areas": AREAS, "types": TYPES, "statuses": STATUSES,
        "notes_form": NotesForm(initial={"notes": spec.notes}), "filtered": any(f.values()),
        "doc_report": spec.report, "no_text_ranges": page_ranges(spec.report.no_text_pages) if spec.report else [],
        **_retranslate_context(spec),
    })


def _retranslate_context(spec):
    from reviews.models import Profile
    profile = Profile.objects.filter(name=spec.profile).first()
    latest = profile.latest if profile else None
    newer = latest if latest and spec.profile_revision_id and latest.pk != spec.profile_revision_id else None
    return {"newer_revision": newer, "removed": removed_requirements(spec),
            "carry": carry_counts(spec) if spec.retranslated_from_id else None,
            "superseded_by": list(spec.retranslations.all())}


@require_POST
def spec_notes(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    form = NotesForm(request.POST)
    if form.is_valid():
        spec.notes = form.cleaned_data["notes"]
        spec.save(update_fields=["notes"])
        messages.success(request, "Notes saved.")
    return redirect("spec_detail", pk=pk)


def unassigned(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    return render(request, "reviews/unassigned.html",
                  {"spec": spec, "rows": spec.rows.filter(assigned=False)})


def _csv_response(name: str, header: list[str], rows) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response.write("﻿")
    w = csv.writer(response)
    w.writerow(header)
    w.writerows(rows)
    return response


def export_review(request, pk):
    spec = get_object_or_404(Specification, pk=pk)

    def value(r, col):
        if col == "document_type":
            return spec.document_type
        if col == "kb_version":
            return str(spec.kb_version)
        if col == "profile":
            return spec.profile
        if col == "profile_rev":
            return spec.profile_revision.rev if spec.profile_revision else ""
        if col == "data_version":
            return spec.data_version
        if col == "key_characteristic":
            return "yes" if r.key_characteristic else "no"
        if col == "flags":
            return "; ".join(r.flag_list)
        v = getattr(r, col)
        return v.isoformat() if hasattr(v, "isoformat") else ("" if v is None else v)

    return _csv_response(f"{slugify(spec.name) or 'spec'}-review.csv", REVIEW_COLUMNS,
                         ([value(r, c) for c in REVIEW_COLUMNS] for r in spec.requirements.all()))


def export_tests(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    cases = Case.objects.filter(requirement__spec=spec).select_related("requirement")
    return _csv_response(f"{slugify(spec.name) or 'spec'}-tests.csv",
                         ["req_id", "expected", "actual", "inputs", "tested_by", "run_at", "current"],
                         ([c.requirement.req_id, c.expected, c.actual, json.dumps(c.inputs), c.tested_by,
                           c.run_at.isoformat(), "yes" if c.is_current else "no"] for c in cases))


SOURCE_LINE = re.compile(r"^(\d+): ?(.*)$")


def _source_lines(text: str) -> list[dict]:
    lines, in_rationale = [], False
    for raw in text.split("\n"):
        m = SOURCE_LINE.match(raw)
        number, body = (m.group(1), m.group(2)) if m else ("", raw)
        if body.startswith("Rationale:"):
            in_rationale = True
        lines.append({"number": number, "text": body, "rationale": in_rationale})
    return lines


STALE_PAGE = ("Not saved: the code changed since this page was loaded. "
              "The page has been reloaded; check the code and try again.")


def _page_is_current(request, req) -> bool:
    return request.POST.get("code_hash") == code_hash(req.code)


def _get_req(pk, req_id):
    return get_object_or_404(Requirement.objects.select_related("spec").defer("spec__source_file"),
                             spec_id=pk, req_id=req_id)


def requirement(request, pk, req_id):
    req = _get_req(pk, req_id)
    siblings = list(req.spec.requirements.values_list("req_id", flat=True))
    i = siblings.index(req.req_id)
    kb = spec_knowledge(req.spec)
    previous = None
    if req.carry_note and req.spec.retranslated_from_id:
        previous = req.spec.retranslated_from.requirements.filter(req_id=req.req_id).first()
    context = {
        "previous": previous,
        "spec": req.spec, "req": req, "source_lines": _source_lines(req.source_text),
        "prev_id": siblings[i - 1] if i > 0 else None,
        "next_id": siblings[i + 1] if i + 1 < len(siblings) else None,
        "position": i + 1, "count": len(siblings),
        "code_form": CodeForm(initial={"code": req.code}),
        "signoff_form": SignoffForm(initial={
            "status": req.status, "reviewed_by": req.reviewed_by, "reviewed_date": req.reviewed_date,
            "approved_by": req.approved_by, "approved_date": req.approved_date, "area": req.area,
            "categories": req.categories, "notes": req.notes,
            "key_characteristic": req.key_characteristic, "kc_note": req.kc_note, "kc_owner": req.kc_owner,
            "deliverable": req.deliverable}),
        "evidence": req.test_evidence(),
        "strengths": _strength_rows(kb), "kc_help": _kc_help(), "kb": kb,
        "code_hash": code_hash(req.code),
    }
    context.update(_test_panel_context(req))
    return render(request, "reviews/requirement.html", context)


def _test_panel_context(req) -> dict:
    runnable = is_runnable(req.code)
    inputs = [{"name": f"in_{i}", "key": spec.key, "kind": spec.kind}
              for i, spec in enumerate(inputs_for(req.code))] if runnable else []
    tests = [{"case": c, "current": c.code_snapshot == req.code} for c in req.tests.all()]
    return {"runnable": runnable, "inputs": inputs, "tests": tests}


def _save_test(request, req, values: dict, expected: str, tester: str) -> None:
    """Run the requirement's current code on the values; save the test unless it errors."""
    result = evaluate(req.code, values)
    if result.outcome == "error":
        messages.error(request, f"Test not saved: {result.detail}")
        return
    Case.objects.create(requirement=req, inputs=values, expected=expected, actual=result.outcome,
                        detail=result.detail, code_snapshot=req.code, tested_by=tester)
    if result.outcome == expected:
        messages.success(request, f"Result {result.outcome.upper()} matches expected. {result.detail}")
    else:
        messages.warning(request, f"Result {result.outcome.upper()} does not match expected "
                                  f"{expected.upper()}. {result.detail}")


@require_POST
def test_run(request, pk, req_id):
    req = _get_req(pk, req_id)
    if not _page_is_current(request, req):
        messages.error(request, STALE_PAGE)
        return redirect("requirement", pk=pk, req_id=req_id)
    if not is_runnable(req.code):
        messages.error(request, "This requirement has no runnable code.")
        return redirect("requirement", pk=pk, req_id=req_id)
    expected = request.POST.get("expected", "")
    tester = request.POST.get("tested_by", "").strip()
    problems = []
    if expected not in ("pass", "fail"):
        problems.append("Choose the expected result (Pass or Fail)")
    if not tester:
        problems.append("Tested by is required")
    if problems:
        for p in problems:
            messages.error(request, f"Test not run: {p}")
        return redirect("requirement", pk=pk, req_id=req_id)
    values = {}
    for i, spec in enumerate(inputs_for(req.code)):
        raw = request.POST.get(f"in_{i}")
        values[spec.key] = (raw is not None) if spec.kind == "bool" else (raw or "").strip()
    _save_test(request, req, values, expected, tester)
    return redirect("requirement", pk=pk, req_id=req_id)


@require_POST
def test_rerun(request, pk, req_id, test_id):
    req = _get_req(pk, req_id)
    case = get_object_or_404(Case, pk=test_id, requirement=req)
    tester = request.POST.get("tested_by", "").strip()
    if not tester:
        messages.error(request, "Test not run: Tested by is required")
    elif not is_runnable(req.code):
        messages.error(request, "This requirement has no runnable code.")
    else:
        _save_test(request, req, dict(case.inputs), case.expected, tester)
    return redirect("requirement", pk=pk, req_id=req_id)


@require_POST
def test_delete(request, pk, req_id, test_id):
    req = _get_req(pk, req_id)
    get_object_or_404(Case, pk=test_id, requirement=req).delete()
    messages.info(request, "Test deleted.")
    if req.status in ("Reviewed", "Approved") and signoff_problems(req, req.status, req.reviewed_by,
                                                                   req.approved_by):
        messages.warning(request, f"{req.req_id} was {req.status}; with this test gone it no longer has a "
                                  "passing and a failing test on the current code, so it was set back to Draft.")
        req.status = "Draft"
        req.save(update_fields=["status"])
    return redirect("requirement", pk=pk, req_id=req_id)


@require_POST
def requirement_code(request, pk, req_id):
    req = _get_req(pk, req_id)
    form = CodeForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter the code.")
    else:
        problems, info = save_code(req, form.cleaned_data["code"])
        for p in problems:
            messages.error(request, f"Code not saved: {p}")
        if info:
            messages.info(request, info)
    return redirect("requirement", pk=pk, req_id=req_id)


@require_POST
def requirement_not_applicable(request, pk, req_id):
    req = _get_req(pk, req_id)
    if not _page_is_current(request, req):
        messages.error(request, STALE_PAGE)
        return redirect("requirement", pk=pk, req_id=req_id)
    name = request.POST.get("reviewed_by", "").strip()
    why = request.POST.get("justification", "").strip()
    problems = []
    if not name:
        problems.append("Not saved: Reviewed by is required to mark a requirement not applicable")
    if not why:
        problems.append("Not saved: a justification is required to mark a requirement not applicable")
    people = people_problem(name, ENGINEER) if name else None
    if people:
        problems.append(f"Not saved: {people}")
    if problems:
        for p in problems:
            messages.error(request, p)
        return redirect("requirement", pk=pk, req_id=req_id)
    req.code = ""
    req.applicability = "Not applicable"
    req.na_justification = why
    req.status = "Reviewed"
    req.type = "Informational"
    req.reviewed_by = person_name(name)
    req.reviewed_date = datetime.date.today()
    req.approved_by, req.approved_date = "", None
    req.save()
    messages.success(request, f"{req.req_id} marked not applicable by {name} and is Reviewed; quality approves it "
                              "next. Its code is now blank; to bring it back, open it, enter code and save.")
    return redirect("spec_detail", pk=pk)


def approve_informational_view(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    if request.method == "POST":
        name = request.POST.get("approved_by", "").strip()
        if not name:
            messages.error(request, "Not saved: Approved by is required")
            return redirect("approve_informational", pk=pk)
        people = people_problem(name, QUALITY)
        if people:
            messages.error(request, f"Not saved: {people}")
            return redirect("approve_informational", pk=pk)
        name = person_name(name)
        approved, skipped = approve_informational(spec, name, request.POST.getlist("ids"))
        messages.success(request, f"Approved {len(approved)} informational items as {name}.")
        if skipped:
            messages.warning(request, f"Skipped {len(skipped)} item(s) you reviewed yourself (independent approval "
                                      f"needs another person): {', '.join(skipped)}")
        return redirect("spec_detail", pk=pk)
    return render(request, "reviews/approve_informational.html",
                  {"spec": spec, "items": list(eligible_informational(spec))})


@require_POST
def requirement_signoff(request, pk, req_id):
    req = _get_req(pk, req_id)
    if not _page_is_current(request, req):
        messages.error(request, STALE_PAGE)
        return redirect("requirement", pk=pk, req_id=req_id)
    form = SignoffForm(request.POST)
    if not form.is_valid():
        for field, errs in form.errors.items():
            messages.error(request, f"{field}: {' '.join(errs)}")
        return redirect("requirement", pk=pk, req_id=req_id)
    d = form.cleaned_data
    problems = signoff_problems(req, d["status"], d["reviewed_by"], d["approved_by"],
                                d["key_characteristic"], d["kc_note"], d["kc_owner"])
    if problems:
        for p in problems:
            messages.error(request, f"Not saved: {p}")
        return redirect("requirement", pk=pk, req_id=req_id)
    today = datetime.date.today()
    req.status = d["status"]
    req.reviewed_by = person_name(d["reviewed_by"]) if d["reviewed_by"].strip() else ""
    req.approved_by = person_name(d["approved_by"]) if d["approved_by"].strip() else ""
    req.reviewed_date = d["reviewed_date"] or (today if req.reviewed_by else None)
    req.approved_date = d["approved_date"] or (today if req.approved_by else None)
    req.area = d["area"]
    req.categories = d["categories"].strip() or "all"
    req.notes = d["notes"]
    req.key_characteristic = d["key_characteristic"]
    req.kc_note, req.kc_owner = d["kc_note"].strip(), d["kc_owner"].strip()
    if d["deliverable"]:
        req.deliverable = d["deliverable"]
    req.save()
    messages.success(request, f"Saved: {req.req_id} is {req.status}.")
    return redirect("requirement", pk=pk, req_id=req_id)


SCRIPTS_DIR = __import__("pathlib").Path(__file__).resolve().parent / "nx_scripts"
SCRIPTS = {
    "discovery_journal": (
        "Discovery journal",
        "Read-only NX Open Python journal. Play it in NX with a part or assembly open: it walks the "
        "assembly down to every part and writes date-stamped CSV files of what NX and Teamcenter "
        "provide (attributes, materials, constraints, PMI and notes, expressions), plus the calls "
        "that failed. It changes nothing in the model or in Teamcenter."),
}


def scripts(request):
    items = [{"name": name, "title": title, "about": about} for name, (title, about) in SCRIPTS.items()]
    return render(request, "reviews/scripts.html", {"items": items})


def script_download(request, name):
    if name not in SCRIPTS:
        raise Http404("No such script")
    data = (SCRIPTS_DIR / f"{name}.py").read_bytes()
    response = HttpResponse(data, content_type="text/x-python; charset=utf-8")
    response["Content-Disposition"] = content_disposition_header(True, f"{name}.py")
    return response
