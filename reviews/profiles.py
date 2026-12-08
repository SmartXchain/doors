"""Profile pages: the settings layout (sections, help texts) and revision diffs."""
from __future__ import annotations

import difflib

from translator.profile import Profile as ProfileSettings

# (section, [(key, label, help, example)]) — help paraphrases the comments of the seed profiles.
SECTIONS: list[tuple[str, list[tuple[str, str, str, str]]]] = [
    ("Document", [
        ("name", "Name", "Lower-case letters, digits and dashes. Fixed once the profile is created.", "acme-spec"),
        ("document_kind", "Document kind",
         "Specification, standard or handbook: decides which sections should not hold requirements "
         "(handbooks hold none).", "standard"),
        ("mode", "Mode", "numbered: requirements start with a section number. sentence: no numbering; each "
         "sentence with a requirement word becomes a requirement.", "numbered"),
    ]),
    ("Finding requirements", [
        ("id_regex", "Requirement number",
         "Regular expression for the line that starts a requirement. Named groups: id (number), title "
         "(optional, ends with a period), rest (the text after it).",
         r"^(?P<id>\d+(?:\.\d+)+)\.?\s+(?P<title>[A-Z][^.]{0,120}?)\.\s*(?P<rest>.*)$"),
        ("subitem_regex", "Lettered sub-items",
         "Lettered items with their own title that become their own requirement (\"a. Title. Text\" -> 5.2.a). "
         "Untitled list items stay inside the parent. Leave blank to keep all items inside.",
         r"^(?P<id>[a-z])\.\s+(?P<title>[A-Z][^.]{0,80}?)\.\s+(?P<rest>\S.*)$"),
    ]),
    ("Text to skip", [
        ("heading_regex", "Headings",
         "Section headings that end the current requirement and are not kept, such as all-capital headings.",
         r"^\d+(?:\.\d+)*\s+[A-Z][A-Z ,&/()-]+$"),
        ("remove_regexes", "Page headers and footers",
         "One regular expression per line; matching rows (page numbers, document number, distribution notes) "
         "are removed before reading. Row numbers are never changed.", r"^\d{1,3}$"),
        ("toc_regex", "Table-of-contents lines", "Rows like \"4.2 Materials ........ 12\" are removed.",
         r"\.{4,}\s*\d+\s*$"),
        ("rationale_regex", "Rationale lines", "Rows that start the explanation kept beside a requirement.",
         r"^Rationale:"),
    ]),
    ("Scope", [
        ("include_prefixes", "Sections included",
         "One section prefix per line (4, 5, A ...). Blank = every section.", "4"),
        ("exclude_prefixes", "Sections excluded", "One section prefix per line; these are skipped.", "6"),
    ]),
    ("Areas", [
        ("area_rules", "Section to area",
         "One rule per line, \"prefix: area\". The longest matching prefix wins; other sections are Other.",
         "C.2: Parts list"),
    ]),
    ("Wording", [
        ("strength_words", "Requirement words",
         "Only for a customer who uses words differently: one strength per line, \"Strength: word, word\". "
         "Mandatory must keep shall and must. Blank = the Definitions page.", "Mandatory: shall, must, will"),
        ("patterns_file", "Customer patterns file",
         "Extra translation patterns for this customer's wording, tried before the shared ones.", ""),
    ]),
]

LABELS = {key: label for _, fields in SECTIONS for key, label, _, _ in fields}


def display_lines(key: str, value) -> list[str]:
    """A setting as the lines shown on the page and compared between revisions."""
    if key == "area_rules":
        return [f"{r.prefix}: {r.area}" if hasattr(r, "prefix") else f"{r['prefix']}: {r['area']}" for r in value]
    if key == "strength_words":
        return [f"{name}: {', '.join(words)}" for name, words in value.items()]
    if isinstance(value, list):
        return [str(v) for v in value]
    return [] if value in (None, "") else [str(value)]


def sections_for(settings: ProfileSettings) -> list[dict]:
    """[{title, fields: [{key, label, help, example, lines}]}] for a revision's settings."""
    out = []
    for title, fields in SECTIONS:
        out.append({"title": title, "fields": [
            {"key": k, "label": label, "help": help_text, "example": example,
             "lines": display_lines(k, getattr(settings, k))}
            for k, label, help_text, example in fields]})
    return out


def _compare_lines(settings: ProfileSettings) -> list[str]:
    return [f"{LABELS[k]}: {line}" for _, fields in SECTIONS for k, *_ in fields
            for line in display_lines(k, getattr(settings, k))]


def revision_diffs(profile) -> list[dict]:
    """Each revision, newest first, with its changed setting lines against the previous revision."""
    revisions = list(profile.revisions.all())
    out, previous = [], []
    for rev in revisions:
        try:
            lines = _compare_lines(rev.settings())
        except ValueError as exc:
            lines = [f"(settings could not be read: {exc})"]
        diff = []
        for line in difflib.ndiff(previous, lines):
            if line.startswith("+ "):
                diff.append(("add", line[2:]))
            elif line.startswith("- "):
                diff.append(("remove", line[2:]))
        out.append({"rev": rev.rev, "label": rev.label, "created_at": rev.created_at, "changed_by": rev.changed_by,
                    "reason": rev.reason, "lines": diff})
        previous = lines
    return list(reversed(out))


def export_text(rev) -> str:
    """The revision as a YAML file for manage.py translate --profile: header comment and `revision:` set."""
    import re
    from django.utils import timezone
    body = re.sub(r"(?m)^revision:.*\n?", "", rev.settings_yaml).rstrip("\n")
    return (f"# {rev.profile.name} Rev {rev.label} — exported {timezone.localtime():%Y-%m-%d %H:%M}\n"
            f"{body}\nrevision: '{rev.rev}'\n")
