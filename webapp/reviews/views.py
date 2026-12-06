from django.shortcuts import render


def spec_list(request):
    return render(request, "reviews/spec_list.html", {})
