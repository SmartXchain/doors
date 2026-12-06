import csv
import json

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from reqtool.models import AREAS, REVIEW_COLUMNS, STATUSES, TYPES
from reviews.forms import NotesForm, UploadForm
from reviews.models import Requirement, Specification
from reviews.models import TestCase as Case
from reviews.services import UploadError, import_spec, spec_summary


def spec_list(request):
    specs = []
    for spec in Specification.objects.all():
        s = spec_summary(spec)
        specs.append({"spec": spec, "summary": s})
    return render(request, "reviews/spec_list.html", {"specs": specs})


def upload(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    error = None
    if request.method == "POST" and form.is_valid():
        f = form.cleaned_data["file"]
        try:
            spec = import_spec(form.cleaned_data["name"], f.read(), f.name, form.cleaned_data["profile"])
        except UploadError as exc:
            error = str(exc)
        else:
            messages.success(request, f"Uploaded {spec.name}: {spec.requirements.count()} requirements.")
            return redirect("spec_detail", pk=spec.pk)
    return render(request, "reviews/upload.html", {"form": form, "error": error})


def spec_detail(request, pk):
    spec = get_object_or_404(Specification, pk=pk)
    reqs = spec.requirements.all()
    f = {k: request.GET.get(k, "").strip() for k in ("q", "area", "type", "status")}
    if f["q"]:
        reqs = reqs.filter(Q(req_id__icontains=f["q"]) | Q(title__icontains=f["q"])
                           | Q(source_text__icontains=f["q"]) | Q(code__icontains=f["q"]))
    for key in ("area", "type", "status"):
        if f[key]:
            reqs = reqs.filter(**{key: f[key]})
    rows = []
    for r in reqs.prefetch_related("tests"):
        rows.append({"req": r, "evidence": r.test_evidence()})
    return render(request, "reviews/spec_detail.html", {
        "spec": spec, "summary": spec_summary(spec), "rows": rows, "filters": f,
        "areas": AREAS, "types": TYPES, "statuses": STATUSES,
        "notes_form": NotesForm(initial={"notes": spec.notes}), "filtered": any(f.values()),
    })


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


def requirement(request, pk, req_id):
    req = get_object_or_404(Requirement, spec_id=pk, req_id=req_id)
    return render(request, "reviews/requirement.html", {"spec": req.spec, "req": req})
