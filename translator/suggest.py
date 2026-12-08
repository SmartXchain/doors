"""Draft a profile for a new specification by looking at its rows."""
from __future__ import annotations

import re
from collections import Counter

import yaml

from translator.records import Row
from translator.profile import Profile

REPEAT_THRESHOLD = 5      # page furniture repeats at least this often...
RELATIVE_THRESHOLD = 0.3  # ...and at least this share of the most repeated line...
SPREAD_THRESHOLD = 0.5    # ...and spreads over at least this share of the document
MIN_IDS = 3

STYLES = {
    "dotted": (re.compile(r"^(?:\d+|[A-Z])(?:\.\d+)+\.?\s+[A-Z]"),
               r"^(?P<id>(?:\d+|[A-Z])(?:\.\d+)+)\.?\s+(?:(?P<title>[A-Z][^.]{0,80}?)\.\s*)?(?P<rest>.*)$"),
    "dotted-lettered": (re.compile(r"^\d+(?:\.\d+)*\.[a-z]\.?\s+"),
                        r"^(?P<id>\d+(?:\.\d+)*\.[a-z])\.?\s+(?:(?P<title>[A-Z][^.]{0,80}?)\.\s*)?(?P<rest>.*)$"),
    "PREFIX-####": (re.compile(r"^[A-Z]{2,6}-\d+\.?\s+"),
                    r"^(?P<id>[A-Z]{2,6}-\d+)\.?\s+(?:(?P<title>[A-Z][^.]{0,80}?)\.\s+(?=\S))?(?P<rest>.*)$"),
}


def _generalize(text: str) -> str:
    """Escaped literal with every run of digits replaced by \\d+."""
    return "^" + r"\d+".join(re.escape(part) for part in re.split(r"\d+", text)) + "$"


def _dump(key: str, value) -> str:
    return yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True, width=1000)


def suggest_profile(rows: list[Row], name: str) -> str:
    out = [f"# Suggested profile for {name}. Generated from the rows; check every line.",
           _dump("name", name)]

    counts = {style: [r for r in rows if rx.match(r.text)] for style, (rx, _) in STYLES.items()}
    style, hits = max(counts.items(), key=lambda kv: len(kv[1]))
    if len(hits) >= MIN_IDS:
        out.append(f"# numbering style: {style} ({len(hits)} rows, e.g. row {hits[0].number}: {hits[0].text[:60]!r})")
        out.append(_dump("mode", "numbered"))
        out.append(_dump("id_regex", STYLES[style][1]))
    else:
        out.append("# numbering style: none found; each shall/must/will sentence becomes a requirement")
        out.append(_dump("mode", "sentence"))

    groups: dict[str, list[Row]] = {}
    for r in rows:
        groups.setdefault(_generalize(r.text), []).append(r)
    removals: list[str] = []
    comments: list[str] = []
    top = max((len(m) for m in groups.values()), default=0)
    first, last = (rows[0].number, rows[-1].number) if rows else (0, 0)
    doc_span = max(last - first, 1)
    for rx, members in groups.items():
        digits_only = members[0].text.strip().isdigit()
        spread = (members[-1].number - members[0].number) / doc_span
        if len(members) >= max(REPEAT_THRESHOLD, RELATIVE_THRESHOLD * top) and spread >= SPREAD_THRESHOLD:
            pattern = r"^\d{1,4}$" if digits_only else rx
            if pattern not in removals:
                removals.append(pattern)
                comments.append(f"# Repeated line seen {len(members)} times, e.g. row {members[0].number}: "
                                f"{members[0].text[:60]!r}")
    if removals:
        out += comments
        out.append(_dump("remove_regexes", removals))

    toc = [r for r in rows if re.search(Profile.model_fields["toc_regex"].default, r.text)]
    if toc:
        out.append(f"# {len(toc)} table-of-contents lines found (e.g. row {toc[0].number}); "
                   "the default toc_regex removes them")

    out.append("# Next: set include_prefixes / exclude_prefixes and area_rules for this specification.")
    return "\n".join(out) + "\n"
