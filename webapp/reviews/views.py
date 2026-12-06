from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from reviews.forms import UploadForm
from reviews.models import Specification
from reviews.services import UploadError, import_spec


def spec_list(request):
    return render(request, "reviews/spec_list.html", {"specs": Specification.objects.all()})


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
    return render(request, "reviews/spec_detail.html", {"spec": spec})
