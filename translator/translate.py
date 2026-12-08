"""Offline translator: requirement text -> code, using the pattern library.

Deterministic: sentences and patterns are tried in a fixed order and the
spaCy model is pinned, so the same requirement always gives the same code.
"""
from __future__ import annotations

import ast
import re
from typing import Optional, Protocol

from translator.knowledge import Classification, Knowledge, classify_all, load_knowledge
from translator.knowledge import sentence_strength as _sentence_strength
from translator.records import Requirement, Translation
from translator.nlp import get_nlp
from translator.patterns import PLACEHOLDER, Pattern
from translator.vocabulary import ELEMENT_ALIASES, NAMED_SETS

TYPE_FOR_KIND = {"data": "Data check", "evidence": "Evidence"}
MANUAL_TYPE = "Needs manual translation"
FUNCTION_FOR_KIND = {"data": "rule", "evidence": "evidence"}
FINITE_TAGS = {"VBZ", "VBP", "VBD", "MD"}
DEFAULT_REQUIREMENT_WORDS = ("shall", "must")


class Translator(Protocol):
    """Anything that turns a requirement into a translation.

    A later local language model can implement this for the requirements
    the patterns leave as manual.
    """

    def translate(self, req: Requirement) -> Translation: ...


def _escape(value: str) -> str:
    """Text safe inside a double-quoted Python string literal."""
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "".join(out)


class PatternTranslator:
    def __init__(self, patterns: list[Pattern], kb: Optional[Knowledge] = None, requirement_words=None):
        # requirement_words is accepted for older callers; strength now comes from the knowledge base.
        self._patterns = [(p, p.compiled()) for p in patterns]
        self._kb = kb or load_knowledge()

    def _normalize(self, how: str, value: str) -> str:
        value = value.strip()
        if how == "lemma":
            return "".join(t.lemma_.lower() + t.whitespace_ for t in get_nlp()(value)).strip()
        if how == "lower":
            return value.lower()
        if how == "element":
            low = value.lower()
            return ELEMENT_ALIASES.get(low, low)
        return value

    def _values(self, pattern: Pattern, match: re.Match, sentence: str) -> Optional[dict[str, str]]:
        """Normalized captures, or None when the pattern's extra conditions fail."""
        values = {}
        for name, captured in match.groupdict().items():
            captured = captured or ""
            if name in pattern.no_finite_verb:
                # Tag words in the context of the whole sentence ("lead" alone parses as a verb).
                start, end = match.span(name)
                if any(start <= t.idx < end and (t.tag_ in FINITE_TAGS or t.pos_ == "AUX")
                       for t in get_nlp()(sentence)):
                    return None
            how = pattern.normalize.get(name)
            value = self._normalize(how, captured) if how else captured.strip()
            if name in pattern.allowed and value not in NAMED_SETS[pattern.allowed[name]]:
                return None
            values[name] = value
        return values

    def _match(self, pattern: Pattern, rx: re.Pattern, sentence: str) -> Optional[dict[str, str]]:
        for m in rx.finditer(sentence):
            values = self._values(pattern, m, sentence)
            if values is not None:
                return {k: PLACEHOLDER.sub(lambda ph: _escape(values[ph.group(1)]), v)
                        for k, v in pattern.fields.items()}
        return None

    def _manual(self, req: Requirement, extra: dict) -> Translation:
        return Translation(req_id=req.req_id, type=MANUAL_TYPE, translated_by="manual",
                           code=f'manual("{_escape(req.req_id)}")', **extra)

    def translate(self, req: Requirement, cls: Optional[Classification] = None) -> Translation:
        if cls is None:
            cls = classify_all([req], self._kb)[0]
        extra = {"strength": cls.strength, "flags": cls.flags, "kc_suggestion": cls.kc_suggestion,
                 "deliverable": cls.deliverable}
        if cls.strength == "Recommended":
            return Translation(req_id=req.req_id, type="Recommendation", translated_by="strength:Recommended",
                               code=f'manual("{_escape(req.req_id)}")', **extra)
        informational = Translation(req_id=req.req_id, type="Informational",
                                    translated_by=f"strength:{cls.strength}", code="", **extra)
        # Descriptive and Capability ("can") text is not a requirement by its words, but a
        # translation pattern may still recognise one; Permissive/Declarative never are.
        if cls.strength not in ("Mandatory", "Descriptive", "Capability"):
            return informational
        descriptive = cls.strength != "Mandatory"
        sentence_strength = {}
        for s, st in cls.sentences:
            sentence_strength.setdefault(" ".join(s.split()), st)
        doc = get_nlp()(req.sentence or req.text)
        sentences = [s.text.strip() for s in doc.sents if s.text.strip()]
        lemmas = {t.lemma_.lower() for t in doc}
        usable = [(p, rx) for p, rx in self._patterns if all(l.lower() in lemmas for l in p.requires_lemmas)]

        primary = None
        for i, sentence in enumerate(sentences):
            for pattern, rx in usable:
                if pattern.role == "primary":
                    fields = self._match(pattern, rx, sentence)
                    if fields is not None:
                        primary = (pattern, fields, i)
                        break
            if primary:
                break
        if primary is None:
            return informational if descriptive else self._manual(req, extra)

        pattern, fields, primary_index = primary
        if descriptive:
            # No requirement word, but a translation pattern recognises a requirement
            # (e.g. a "Use of X." list item): translate it and ask the engineer to confirm.
            extra = {**extra, "strength": "Mandatory",
                     "flags": list(cls.flags) + [f"mandatory by pattern {pattern.id}: no mandatory word "
                                                 f"({cls.strength}); confirm it is a requirement"]}
        used = [pattern.id]
        covered = {primary_index}
        for mod, rx in usable:
            if mod.role != "modifier":
                continue
            for i, sentence in enumerate(sentences):
                mod_fields = self._match(mod, rx, sentence)
                if mod_fields is not None:
                    for k, v in mod_fields.items():
                        fields.setdefault(k, v)
                    used.append(mod.id)
                    covered.add(i)
                    break

        def strength_of(s: str) -> str:
            known = sentence_strength.get(" ".join(s.split()))
            return known or _sentence_strength(s, self._kb)

        left = [s for i, s in enumerate(sentences) if i not in covered and strength_of(s) == "Mandatory"]
        recommended = [s for i, s in enumerate(sentences) if i not in covered and strength_of(s) == "Recommended"]
        lines = [f'{FUNCTION_FOR_KIND[pattern.kind]}("{_escape(req.req_id)}"']
        lines += [f"  {k} = {v}" for k, v in fields.items()]
        code = ",\n".join(lines)
        notes = []
        if left:
            used.append("PARTIAL")
            notes.append(f"  # NOTE: {len(left)} more requirement sentence(s) not translated;"
                         " review the source text")
        notes += ["  # NOTE: recommended (should) sentence not translated; adopt or justify"] * len(recommended)
        if notes:
            code += "\n" + "\n".join(notes) + "\n"
        code += ")"
        try:
            ast.parse(code, mode="eval")
        except SyntaxError:
            return self._manual(req, extra)
        return Translation(req_id=req.req_id, type=TYPE_FOR_KIND[pattern.kind],
                           translated_by="+".join(used), code=code, **extra)
