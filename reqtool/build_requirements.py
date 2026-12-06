"""Turn a customer's row/text list into whole requirements, following a profile."""
from __future__ import annotations

import re
import string

from reqtool.models import Requirement, Row
from reqtool.profile import Profile


def build_requirements(rows: list[Row], profile: Profile) -> list[Requirement]:
    kept = _remove_furniture(rows, profile)
    if profile.mode == "sentence":
        return _sentence_mode(kept, profile)
    return _numbered_mode(kept, profile)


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


def _numbered_mode(rows: list[Row], profile: Profile) -> list[Requirement]:
    id_rx = re.compile(profile.id_regex)
    heading_rx = re.compile(profile.heading_regex) if profile.heading_regex else None
    rationale_rx = re.compile(profile.rationale_regex) if profile.rationale_regex else None
    sub_rx = re.compile(profile.subitem_regex) if profile.subitem_regex else None

    found: list[dict] = []
    current: dict | None = None
    for row in rows:
        if heading_rx and heading_rx.match(row.text):
            current = None
            continue
        m = id_rx.match(row.text)
        if m:
            rest = (m.group("rest") or "").strip()
            title = (m.groupdict().get("title") or "").strip() or rest[:60]
            current = {"id": m.group("id"), "parent": m.group("id"), "title": title,
                       "lines": [], "rationale": [], "in_rationale": False}
            if rest:
                current["lines"].append(Row(number=row.number, text=rest))
            found.append(current)
            continue
        if current is None:
            continue
        s = sub_rx.match(row.text) if sub_rx and not current["in_rationale"] else None
        if s:
            parent = current["parent"]
            rest = (s.group("rest") or "").strip()
            title = (s.groupdict().get("title") or "").strip() or rest[:60]
            current = {"id": f"{parent}.{s.group('id')}", "parent": parent, "title": title,
                       "lines": [Row(number=row.number, text=row.text)], "rationale": [], "in_rationale": False}
            found.append(current)
            continue
        if rationale_rx and rationale_rx.search(row.text):
            current["in_rationale"] = True
        (current["rationale"] if current["in_rationale"] else current["lines"]).append(row)

    seen: dict[str, int] = {}
    result: list[Requirement] = []
    for item in found:
        if not item["lines"]:
            continue
        base = item["id"]
        seen[base] = seen.get(base, 0) + 1
        if not profile.in_scope(item["parent"]):
            continue
        req_id = base if seen[base] == 1 else f"{base}-{_suffix(seen[base])}"
        result.append(Requirement(req_id=req_id, title=item["title"], lines=item["lines"],
                                  rationale=item["rationale"], area=profile.area_for(item["parent"])))
    return result


def _sentence_mode(rows: list[Row], profile: Profile) -> list[Requirement]:
    from reqtool.nlp import get_nlp

    spans: list[tuple[int, int, int]] = []  # (start, end, row number)
    parts: list[str] = []
    pos = 0
    for row in rows:
        spans.append((pos, pos + len(row.text), row.number))
        parts.append(row.text)
        pos += len(row.text) + 1
    text = " ".join(parts)
    words = [w.lower() for w in profile.requirement_words]
    word_rx = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.IGNORECASE) if words else None

    result: list[Requirement] = []
    for sent in get_nlp()(text).sents:
        sentence = sent.text.strip()
        if not sentence or not (word_rx and word_rx.search(sentence)):
            continue
        start, end = sent.start_char, sent.end_char
        numbers = [n for (s, e, n) in spans if s < end and e > start]
        lines = [Row(number=n, text=sentence if i == 0 else "") for i, n in enumerate(numbers)]
        n = len(result) + 1
        result.append(Requirement(req_id=f"S-{n:04d}", title=sentence[:60], lines=lines))
    return result
