"""Highlight requirement words (shall, should, may, ...) in source text, coloured by strength."""
from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

from translator.knowledge import load_knowledge, strength_spans

register = template.Library()


@register.filter
def highlight_strength(text: str, kb=None):
    """Escape the text first, then wrap each requirement word in <mark class="st-<Strength>">.

    `kb` is the spec's knowledge base (profile word overrides applied); default: the shared file."""
    text = text or ""
    out, pos = [], 0
    for start, end, name in strength_spans(text, kb or load_knowledge()):
        out.append(escape(text[pos:start]))
        out.append(f'<mark class="st-{name}">{escape(text[start:end])}</mark>')
        pos = end
    out.append(escape(text[pos:]))
    return mark_safe("".join(out))
