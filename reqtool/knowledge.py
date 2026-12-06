"""The translation knowledge base: fixed definitions and rules from standards/definitions.yaml.

Applied deterministically: the same text and the same file version always give the same
result. The standards it is paraphrased from are listed in the file's `sources`.
"""
from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KB = REPO_ROOT / "standards" / "definitions.yaml"

# Strongest first: used to pick a requirement's strength from its sentences.
STRENGTH_RANK = ["Mandatory", "Recommended", "Permissive", "Declarative", "Capability", "Descriptive"]


class StrengthDef(BaseModel):
    name: str
    meaning: str
    phrases: list[str] = []
    words: list[str] = []
    source: str = ""
    translate: bool = False


class Knowledge(BaseModel):
    version: int
    sha256: str
    raw: dict
    strengths: list[StrengthDef]   # match order, as in the file

    def with_overrides(self, strength_words: dict[str, list[str]]) -> "Knowledge":
        """Replace the words of the named strengths and remove those words from all others."""
        if not strength_words:
            return self
        known = {s.name for s in self.strengths}
        unknown = sorted(set(strength_words) - known)
        if unknown:
            raise ValueError(f"strength_words: unknown strength {', '.join(unknown)} "
                             f"(use {', '.join(s.name for s in self.strengths)})")
        if "Mandatory" in strength_words:
            kept = {w.lower() for w in strength_words["Mandatory"]}
            missing = [w for w in ("shall", "must") if w not in kept]
            if missing:
                raise ValueError(f"strength_words: Mandatory must keep {' and '.join(missing)}")
        moved = {w.lower() for words in strength_words.values() for w in words}
        new = []
        for s in self.strengths:
            if s.name in strength_words:
                words = [w.lower() for w in strength_words[s.name]]
            else:
                words = [w for w in s.words if w.lower() not in moved]
            new.append(s.model_copy(update={"words": words}))
        return self.model_copy(update={"strengths": new})

    def strength(self, name: str) -> StrengthDef:
        return next(s for s in self.strengths if s.name == name)


def knowledge_from_bytes(data: bytes) -> Knowledge:
    """A knowledge base from the content of a definitions file (e.g. one stored in a database)."""
    return _from_bytes(bytes(data))


@lru_cache(maxsize=16)
def _from_bytes(data: bytes) -> Knowledge:
    raw = yaml.safe_load(data)
    return Knowledge(version=int(raw["version"]), sha256=hashlib.sha256(data).hexdigest(), raw=raw,
                     strengths=[StrengthDef(**s) for s in raw["strengths"]])


@lru_cache(maxsize=8)
def _load(path: str, mtime: float) -> Knowledge:
    return _from_bytes(Path(path).read_bytes())


def load_knowledge(path: Path = DEFAULT_KB) -> Knowledge:
    path = Path(path)
    return _load(str(path), path.stat().st_mtime)


def _term_regex(term: str) -> re.Pattern:
    body = r"\s+".join(re.escape(part) for part in term.split())
    return re.compile(rf"(?<![\w-]){body}(?![\w-])", re.I)


@lru_cache(maxsize=4096)
def _rx(term: str) -> re.Pattern:
    return _term_regex(term)


def sentence_strength(text: str, kb: Knowledge) -> str:
    """Strength of one sentence: the first strength (file order) whose phrase or word occurs."""
    for s in kb.strengths:
        if any(_rx(p).search(text) for p in s.phrases) or any(_rx(w).search(text) for w in s.words):
            return s.name
    return "Descriptive"


def strength_spans(text: str, kb: Knowledge) -> list[tuple[int, int, str]]:
    """Non-overlapping character spans of requirement words/phrases with their strength."""
    found: list[tuple[int, int, str]] = []
    for s in kb.strengths:
        for term in s.phrases + s.words:
            for m in _rx(term).finditer(text):
                found.append((m.start(), m.end(), s.name))
    # Longest first, then earliest: phrases ("shall not") win over their words ("shall").
    found.sort(key=lambda t: (-(t[1] - t[0]), t[0]))
    taken: list[tuple[int, int, str]] = []
    for span in found:
        if all(span[1] <= a or span[0] >= b for a, b, _ in taken):
            taken.append(span)
    return sorted(taken)


# --- Requirement classification --------------------------------------------------------

class Classification(BaseModel):
    req_id: str
    strength: str
    sentences: list[tuple[str, str]] = []   # (sentence, strength)
    flags: list[str] = []
    kc_suggestion: str = ""
    deliverable: str = "Other"


_SENT_SPLIT = re.compile(r"(?<=[.;:!?])\s+(?=[A-Z(0-9\"“])")
_HEADING = re.compile(r"^(?P<id>[A-Z]?[\dA-Z]*(?:\.[\dA-Za-z]+)*)\.?\s+(?P<title>.+?)\.?\s*$")
_SUBITEM_TAIL = re.compile(r"[.-](?:[a-z]{1,2}|\d+)$")
_NUMBER = re.compile(r"\d")


def _rank(name: str) -> int:
    return STRENGTH_RANK.index(name)


def _stronger(a: str, b: str) -> str:
    return a if _rank(a) <= _rank(b) else b


def _weaker_cap(strength: str, cap: str) -> str:
    """Apply a cap: the result is never stronger than `cap`."""
    return strength if _rank(strength) >= _rank(cap) else cap


def heading_map(headings) -> dict[str, str]:
    """Section headings (rows such as "C.2.4 Prohibited General Parts.") -> {id: title}."""
    out: dict[str, str] = {}
    for row in headings:
        m = _HEADING.match(row.text.strip())
        if m and any(ch.isdigit() for ch in m.group("id")) or (m and len(m.group("id")) == 1):
            out[m.group("id")] = m.group("title").strip()
    return out


def _nearest_heading(req_id: str, headings: dict[str, str]) -> str:
    best = ""
    for hid in headings:
        if (req_id == hid or req_id.startswith(hid + ".")) and len(hid) > len(best):
            best = hid
    return headings.get(best, "")


def _ends_with_lead_in(text: str, cues: list[str]) -> bool:
    t = text.strip().lower()
    return any(t.endswith(c.lower()) or t.rstrip(".").endswith(c.lower()) for c in cues)


def _is_imperative(sentence: str) -> bool:
    from reqtool.nlp import get_nlp

    words = [t for t in get_nlp()(sentence) if not t.is_punct and not t.like_num]
    return bool(words) and words[0].tag_ == "VB"


_LIST_MARKER = re.compile(r"^\(?(?:[a-z]{1,2}|\d{1,3}|[ivx]{1,4})[.)]$", re.I)


def _sentences(text: str) -> list[str]:
    parts = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]
    out: list[str] = []
    for part in parts:
        if out and _LIST_MARKER.match(out[-1]):
            out[-1] = f"{out[-1]} {part}"   # keep "a." with its item text
        else:
            out.append(part)
    return out


def _appendix_caps(reqs, headings: dict[str, str], raw: dict) -> dict[str, str]:
    """Appendix letter -> cap, from the appendix's own statement ("is not a mandatory part ...")."""
    status = raw.get("sections", {}).get("appendix_status", {})
    informational = status.get("informational_cues", [])
    caps: dict[str, str] = {}
    texts = [(r.req_id, r.text) for r in reqs] + [(k, v) for k, v in headings.items()]
    for rid, text in texts:
        letter = rid.split(".")[0]
        if len(letter) == 1 and letter.isalpha() and any(_rx(c).search(text) for c in informational):
            caps[letter] = "Recommended"
    return caps


def classify_all(reqs, kb: Knowledge, document_kind: str = "specification",
                 headings: dict[str, str] | None = None) -> list[Classification]:
    raw = kb.raw
    headings = headings or {}
    lead_cues = raw.get("lead_in", {}).get("ends_with", [])
    imp_cues = raw.get("imperative_procedures", {}).get("lead_in_cues", [])
    heading_cues = raw.get("heading_cues", {}).get("Mandatory", [])
    indefinite = raw.get("indefinite_terms", {}).get("terms", [])
    kc = raw.get("terms", {}).get("Key characteristic", {})
    deliverables = [d for d in raw.get("deliverables", []) if d["name"] != "Other"]
    area_default = raw.get("area_default_deliverable", {})
    kind_sections = raw.get("sections", {}).get(document_kind, {}) if document_kind != "handbook" else {}
    appendix_caps = _appendix_caps(reqs, headings, raw)

    by_id = {r.req_id: r for r in reqs}
    results: list[Classification] = []
    for r in reqs:
        flags: list[str] = []
        sentences: list[tuple[str, str]] = []
        inherited = None      # strength passed on by a lead-in
        imperative = False
        parent = by_id.get(_SUBITEM_TAIL.sub("", r.req_id)) if _SUBITEM_TAIL.search(r.req_id) else None
        if parent is not None and parent is not r and _ends_with_lead_in(parent.text, lead_cues):
            inherited = sentence_strength(_sentences(parent.text)[-1], kb) if parent.text else None
        line_texts = [r.sentence] if getattr(r, "sentence", "") else [line.text for line in r.lines]
        for line_text in line_texts:
            line_sents = []
            for s in _sentences(line_text):
                st = sentence_strength(s, kb)
                if imperative and st != "Mandatory" and _is_imperative(s):
                    st = "Mandatory"
                line_sents.append([s, st])
                if any(_rx(c).search(s) for c in imp_cues):
                    imperative = True
            # A list line under a "shall ... the following:" lead-in is Mandatory. If the line has a
            # weaker word of its own ("may", "should"), it stays Mandatory and is flagged for the engineer.
            if inherited == "Mandatory" and line_sents and all(st != "Mandatory" for _, st in line_sents):
                weaker = sorted({st for _, st in line_sents if st != "Descriptive"}, key=_rank)
                if weaker:
                    flags.append(f"lead-in says 'shall'; item says {'/'.join(weaker)}; confirm it is a requirement")
                for item in line_sents:
                    item[1] = "Mandatory"
            for s, st in line_sents:
                sentences.append((s, st))
                if _ends_with_lead_in(s, lead_cues) and st == "Mandatory":
                    inherited = "Mandatory"
        strength = min((st for _, st in sentences), key=_rank, default="Descriptive")

        if strength == "Descriptive":
            heading = r.title if any(_rx(c).search(r.title) for c in heading_cues) else _nearest_heading(r.req_id, headings)
            if heading and any(_rx(c).search(heading) for c in heading_cues):
                strength = "Mandatory"
                flags.append(f"mandatory by heading: {heading}")

        top = r.req_id.split(".")[0]
        cap = None
        section = kind_sections.get(top) if isinstance(kind_sections, dict) else None
        if section and section.get("strength_cap"):
            cap = section["strength_cap"]
            if strength == "Mandatory":
                # Not dropped: a "shall" where none belongs becomes a Recommendation to adopt or justify.
                source = raw.get("sections", {}).get("shall_not_allowed_source", "")
                flags.append(f"'shall' in section {top} ({section.get('name', '')}) where requirements do not "
                             "normally belong; adopt it as a requirement or justify"
                             + (f" ({source})" if source else ""))
                cap = "Recommended"
        elif top in appendix_caps:
            cap = appendix_caps[top]
            if strength == "Mandatory":
                flags.append(f"appendix {top} is for guidance only")
        if document_kind == "handbook":
            cap = "Recommended"
        if cap:
            strength = _weaker_cap(strength, cap)
            sentences = [(s, _weaker_cap(st, cap)) for s, st in sentences]

        kc_suggestion = ""
        if strength == "Mandatory":
            mandatory_text = " ".join(s for s, st in sentences if st == "Mandatory") or r.text
            for term in indefinite:
                if _rx(term).search(mandatory_text):
                    flags.append(f"ambiguous term: {term}")
            if any(_rx(c).search(mandatory_text) for c in kc.get("cues", [])):
                kc_suggestion = "names a key/critical characteristic"
            else:
                for cue in kc.get("numeric_cues", []):
                    for m in _rx(cue).finditer(mandatory_text):
                        window = mandatory_text[max(0, m.start() - 25):m.end() + 25]
                        if _NUMBER.search(window):
                            kc_suggestion = f"limit or tolerance on a feature: {window.strip()}"
                            break
                    if kc_suggestion:
                        break

        text = f"{r.title} {r.text}"
        deliverable = next((d["name"] for d in deliverables if any(_rx(c).search(text) for c in d.get("cues", []))),
                           area_default.get(r.area, "Other"))
        results.append(Classification(req_id=r.req_id, strength=strength, sentences=sentences, flags=flags,
                                      kc_suggestion=kc_suggestion, deliverable=deliverable))
    return results
