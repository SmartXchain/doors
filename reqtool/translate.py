"""Offline translator: requirement text -> code, using the pattern library.

Deterministic: patterns are tried in a fixed order and the spaCy model is
pinned, so the same requirement always gives the same code.
"""
from __future__ import annotations

import re
from typing import Protocol

from reqtool.models import Requirement, Translation
from reqtool.nlp import get_nlp
from reqtool.patterns import PLACEHOLDER, Pattern
from reqtool.vocabulary import ELEMENT_ALIASES

TYPE_FOR_KIND = {"data": "Data check", "evidence": "Evidence"}
MANUAL_TYPE = "Needs manual translation"
FUNCTION_FOR_KIND = {"data": "rule", "evidence": "evidence"}


class Translator(Protocol):
    """Anything that turns a requirement into a translation.

    A later local language model can implement this for the requirements
    the patterns leave as manual.
    """

    def translate(self, req: Requirement) -> Translation: ...


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


class PatternTranslator:
    def __init__(self, patterns: list[Pattern]):
        self._patterns = [(p, p.compiled()) for p in patterns]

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

    def _fields(self, pattern: Pattern, match: re.Match) -> dict[str, str]:
        values = {}
        for name, captured in match.groupdict().items():
            if captured is None:
                captured = ""
            how = pattern.normalize.get(name)
            values[name] = _escape(self._normalize(how, captured) if how else captured.strip())
        return {k: PLACEHOLDER.sub(lambda m: values[m.group(1)], v) for k, v in pattern.fields.items()}

    def translate(self, req: Requirement) -> Translation:
        doc = get_nlp()(req.text)
        sentences = [s.text.strip() for s in doc.sents if s.text.strip()]
        lemmas = {t.lemma_.lower() for t in doc}

        def usable(p: Pattern) -> bool:
            return all(l.lower() in lemmas for l in p.requires_lemmas)

        primary = None
        for pattern, rx in self._patterns:
            if pattern.role != "primary" or not usable(pattern):
                continue
            for sentence in sentences:
                m = rx.search(sentence)
                if m:
                    primary = (pattern, m)
                    break
            if primary:
                break

        if primary is None:
            return Translation(req_id=req.req_id, type=MANUAL_TYPE, translated_by="manual",
                               code=f'manual("{_escape(req.req_id)}")')

        pattern, m = primary
        fields = self._fields(pattern, m)
        used = [pattern.id]
        for mod, rx in self._patterns:
            if mod.role != "modifier" or not usable(mod):
                continue
            for sentence in sentences:
                mm = rx.search(sentence)
                if mm:
                    for k, v in self._fields(mod, mm).items():
                        fields.setdefault(k, v)
                    used.append(mod.id)
                    break

        lines = [f'{FUNCTION_FOR_KIND[pattern.kind]}("{_escape(req.req_id)}"']
        lines += [f"  {k} = {v}" for k, v in fields.items()]
        code = ",\n".join(lines) + ")"
        return Translation(req_id=req.req_id, type=TYPE_FOR_KIND[pattern.kind],
                           translated_by="+".join(used), code=code)
