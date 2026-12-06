"""The translation knowledge base: fixed definitions and rules from standards/definitions.yaml.

Applied deterministically: the same text and the same file version always give the same
result. The file is paraphrased from MIL-STD-961E/962D/967, DoDM 4120.24, MIL-STD-31000C,
AS9100D and AS9103A; see its header.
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


@lru_cache(maxsize=8)
def _load(path: str, mtime: float) -> Knowledge:
    data = Path(path).read_bytes()
    raw = yaml.safe_load(data)
    return Knowledge(version=int(raw["version"]), sha256=hashlib.sha256(data).hexdigest(), raw=raw,
                     strengths=[StrengthDef(**s) for s in raw["strengths"]])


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
