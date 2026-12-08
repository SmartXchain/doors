"""Template context for every page: which navbar item is the current one."""

NAV_BY_URL_NAME = {
    "home": "/", "spec_list": "/specifications/", "tdp_list": "/data-packages/",
    "definitions": "/definitions/", "scripts": "/scripts/",
    "script_download": "/scripts/",
}


NAV_ITEMS = [("/", "Home"), ("/profiles/", "Profiles"), ("/specifications/", "Specifications"),
             ("/data-packages/", "Data packages"), ("/definitions/", "Definitions"), ("/scripts/", "Scripts"),
             ("/admin/", "Admin")]


def nav(request):
    return {"nav_items": NAV_ITEMS, "people": _people, **_current(request)}


def _people():
    """Active people for the name boxes' suggestions (evaluated only when a page uses it)."""
    from reviews.models import Person
    people = list(Person.objects.filter(active=True))
    return {"engineers": [p.name for p in people if p.role in ("Engineer", "Both")],
            "quality": [p.name for p in people if p.role in ("Quality", "Both")]}


def _current(request):
    match = getattr(request, "resolver_match", None)
    if match is None:
        return {}
    name = match.url_name or ""
    if name in NAV_BY_URL_NAME:
        return {"nav": NAV_BY_URL_NAME[name]}
    if name.startswith("profile"):
        return {"nav": "/profiles/"}
    if name == "upload":
        return {"nav": "/data-packages/" if request.GET.get("type") == "tdp" else "/specifications/"}
    pk = match.kwargs.get("pk")
    if pk is not None:
        from reviews.models import Specification
        doc_type = Specification.objects.filter(pk=pk).values_list("document_type", flat=True).first()
        return {"nav": "/data-packages/" if doc_type == "Technical data package" else "/specifications/"}
    return {}
