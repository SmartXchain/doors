"""Render the definitions knowledge base (nested YAML) as escaped HTML."""
from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

SECTION_TITLES = [
    ("sources", "Sources"), ("strengths", "Requirement words"), ("lead_in", "List lead-ins"),
    ("heading_cues", "Heading cues"), ("imperative_procedures", "Imperative procedures"),
    ("indefinite_terms", "Ambiguous terms"), ("document_types", "Document types"),
    ("sections", "Document sections"), ("verification_methods", "Verification methods"),
    ("verification_terms", "Verification terms"), ("terms", "Quality terms"),
    ("tdp", "Technical data package"), ("deliverables", "Deliverables"),
    ("area_default_deliverable", "Default deliverable per area"),
]


def _label(key) -> str:
    return escape(str(key).replace("_", " ").capitalize() if str(key).islower() else str(key))


def _render(value) -> str:
    if isinstance(value, dict):
        rows = "".join(f'<dt class="col-sm-3">{_label(k)}</dt><dd class="col-sm-9">{_render(v)}</dd>'
                       for k, v in value.items())
        return f'<dl class="row mb-1">{rows}</dl>'
    if isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            return escape(", ".join(str(v) for v in value))
        return "<ul class=\"mb-1\">" + "".join(f"<li>{_render(v)}</li>" for v in value) + "</ul>"
    return escape("" if value is None else str(value))


@register.simple_tag
def definition_sections(raw: dict):
    """[(anchor, title, html)] in reading order; keys not listed come last."""
    known = [k for k, _ in SECTION_TITLES]
    titles = dict(SECTION_TITLES)
    keys = [k for k in known if k in raw] + [k for k in raw if k not in known and k != "version"]
    return [(k, titles.get(k, str(k).replace("_", " ").capitalize()), mark_safe(_render(raw[k]))) for k in keys]
