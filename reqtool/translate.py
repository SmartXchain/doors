"""Offline translator: requirement text -> code, using the pattern library.

Deterministic: sentences and patterns are tried in a fixed order and the
spaCy model is pinned, so the same requirement always gives the same code.
"""
from __future__ import annotations

import ast
import re
from typing import Optional, Protocol

from reqtool.models import Requirement, Translation
from reqtool.nlp import get_nlp
from reqtool.patterns import PLACEHOLDER, Pattern
from reqtool.vocabulary import ELEMENT_ALIASES, NAMED_SETS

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
    def __init__(self, patterns: list[Pattern], requirement_words=DEFAULT_REQUIREMENT_WORDS):
        self._patterns = [(p, p.compiled()) for p in patterns]
        words = [w for w in requirement_words if w]
        self._req_word = re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", re.I) if words else None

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

    def _manual(self, req: Requirement) -> Translation:
        return Translation(req_id=req.req_id, type=MANUAL_TYPE, translated_by="manual",
                           code=f'manual("{_escape(req.req_id)}")')

    def translate(self, req: Requirement) -> Translation:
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
            return self._manual(req)

        pattern, fields, primary_index = primary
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

        left = [s for i, s in enumerate(sentences)
                if i not in covered and self._req_word and self._req_word.search(s)]
        lines = [f'{FUNCTION_FOR_KIND[pattern.kind]}("{_escape(req.req_id)}"']
        lines += [f"  {k} = {v}" for k, v in fields.items()]
        code = ",\n".join(lines)
        if left:
            used.append("PARTIAL")
            code += (f"\n  # NOTE: {len(left)} more requirement sentence(s) not translated;"
                     " review the source text\n")
        code += ")"
        try:
            ast.parse(code, mode="eval")
        except SyntaxError:
            return self._manual(req)
        return Translation(req_id=req.req_id, type=TYPE_FOR_KIND[pattern.kind],
                           translated_by="+".join(used), code=code)
