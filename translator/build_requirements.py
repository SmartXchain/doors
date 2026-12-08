"""Turn a customer's row/text list into whole requirements, following a profile."""
from __future__ import annotations

import re
import string
from dataclasses import dataclass, field

from translator.records import Requirement, Row
from translator.profile import Profile


@dataclass
class Segmentation:
    requirements: list[Requirement]
    unassigned: list[Row] = field(default_factory=list)  # kept text that landed in no requirement
    skipped: list[Row] = field(default_factory=list)     # rows of sections outside the profile's scope
    headings: list[Row] = field(default_factory=list)    # headings and title-only section lines
    mode_used: str = "numbered"


def build_requirements(rows: list[Row], profile: Profile) -> list[Requirement]:
    return segment(rows, profile).requirements


def segment(rows: list[Row], profile: Profile) -> Segmentation:
    kept = _remove_furniture(rows, profile)
    if profile.mode == "numbered":
        id_rx = re.compile(profile.id_regex)
        if any(id_rx.match(r.text) for r in kept):
            return _numbered_mode(kept, profile)
    return _sentence_mode(kept, profile)


def _remove_furniture(rows: list[Row], profile: Profile) -> list[Row]:
    removers = [re.compile(rx) for rx in profile.remove_regexes]
    if profile.toc_regex:
        removers.append(re.compile(profile.toc_regex))
    return [r for r in rows if not any(rx.search(r.text) for rx in removers)]


def _suffix(n: int) -> str:
    # 2 -> "b", 3 -> "c", ... 27 -> "aa"
    letters = string.ascii_lowercase
    n -= 1
    out = ""
    while True:
        out = letters[n % 26] + out
        n = n // 26 - 1
        if n < 0:
            return out


def _numbered_mode(rows: list[Row], profile: Profile) -> Segmentation:
    id_rx = re.compile(profile.id_regex)
    heading_rx = re.compile(profile.heading_regex) if profile.heading_regex else None
    rationale_rx = re.compile(profile.rationale_regex) if profile.rationale_regex else None
    sub_rx = re.compile(profile.subitem_regex) if profile.subitem_regex else None

    seg = Segmentation(requirements=[])
    found: list[dict] = []
    current: dict | None = None
    for row in rows:
        if heading_rx and heading_rx.match(row.text):
            seg.headings.append(row)
            current = None
            continue
        m = id_rx.match(row.text)
        if m:
            rest = (m.group("rest") or "").strip()
            title = (m.groupdict().get("title") or "").strip() or rest[:60]
            current = {"id": m.group("id"), "parent": m.group("id"), "title": title, "id_row": row,
                       "lines": [], "rationale": [], "in_rationale": False}
            if rest:
                current["lines"].append(Row(number=row.number, text=rest))
            found.append(current)
            continue
        if current is None:
            seg.unassigned.append(row)
            continue
        s = sub_rx.match(row.text) if sub_rx and not current["in_rationale"] else None
        if s:
            parent = current["parent"]
            rest = (s.group("rest") or "").strip()
            title = (s.groupdict().get("title") or "").strip() or rest[:60]
            current = {"id": f"{parent}.{s.group('id')}", "parent": parent, "title": title, "id_row": row,
                       "lines": [Row(number=row.number, text=row.text)], "rationale": [], "in_rationale": False}
            found.append(current)
            continue
        if rationale_rx and rationale_rx.search(row.text):
            current["in_rationale"] = True
        (current["rationale"] if current["in_rationale"] else current["lines"]).append(row)

    seen: dict[str, int] = {}
    for item in found:
        if not profile.in_scope(item["parent"]):
            seg.skipped += [item["id_row"]] + item["lines"] + item["rationale"]
            continue
        if not item["lines"]:
            seg.headings.append(item["id_row"])
            seg.unassigned += item["rationale"]
            continue
        base = item["id"]
        seen[base] = seen.get(base, 0) + 1
        req_id = base if seen[base] == 1 else f"{base}-{_suffix(seen[base])}"
        id_row = item["id_row"].number
        seg.requirements.append(Requirement(
            req_id=req_id, title=item["title"], lines=item["lines"], rationale=item["rationale"],
            area=profile.area_for(item["parent"]),
            id_row=None if any(l.number == id_row for l in item["lines"]) else id_row))
    seg.unassigned.sort(key=lambda r: r.number)
    return seg


def _sentence_mode(rows: list[Row], profile: Profile) -> Segmentation:
    from translator.nlp import get_nlp

    spans: list[tuple[int, int, Row]] = []
    parts: list[str] = []
    pos = 0
    for row in rows:
        spans.append((pos, pos + len(row.text), row))
        parts.append(row.text)
        pos += len(row.text) + 1
    text = " ".join(parts)
    words = [w.lower() for w in profile.requirement_words]
    word_rx = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE) if words else None

    seg = Segmentation(requirements=[], mode_used="sentence")
    used: set[int] = set()
    for sent in get_nlp()(text).sents:
        sentence = sent.text.strip()
        if not sentence or not (word_rx and word_rx.search(sentence)):
            continue
        start, end = sent.start_char, sent.end_char
        lines = [row for (s, e, row) in spans if s < end and e > start]
        used |= {r.number for r in lines}
        n = len(seg.requirements) + 1
        seg.requirements.append(Requirement(req_id=f"S-{n:04d}", title=sentence[:60], lines=lines,
                                            sentence=sentence))
    seg.skipped = [r for r in rows if r.number not in used]
    return seg
