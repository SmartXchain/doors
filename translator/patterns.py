"""Pattern library: readable YAML files that map requirement wording to code."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel

from translator.vocabulary import check_expression

PLACEHOLDER = re.compile(r"\{(\w+)\}")


class Pattern(BaseModel):
    id: str
    kind: Literal["data", "evidence"]
    role: Literal["primary", "modifier"] = "primary"
    regex: str
    requires_lemmas: list[str] = []
    normalize: dict[str, Literal["lemma", "lower", "element"]] = {}
    # Groups whose text must not contain a finite verb or modal ("is", "requires", "shall"):
    # keeps "Use of X is optional" from reading as a prohibition of X.
    no_finite_verb: list[str] = []
    # Groups whose (normalized) value must be in a named vocabulary set, e.g. {element: elements}.
    allowed: dict[str, Literal["elements"]] = {}
    fields: dict[str, str]

    def compiled(self) -> re.Pattern:
        return re.compile(self.regex)


def _validate(p: Pattern, source: Path) -> None:
    where = f"pattern {p.id} in {source}"
    try:
        rx = p.compiled()
    except re.error as exc:
        raise ValueError(f"{where}: invalid regex: {exc}") from None
    groups = set(rx.groupindex)
    for key in list(p.normalize) + p.no_finite_verb + list(p.allowed):
        if key not in groups:
            raise ValueError(f"{where}: {key!r} is not a regex group")
    for name, expr in p.fields.items():
        for ph in PLACEHOLDER.findall(expr):
            if ph not in groups:
                raise ValueError(f"{where}: field {name} uses {{{ph}}}, which is not a regex group")
        errors = check_expression(PLACEHOLDER.sub("1", expr))
        if errors:
            raise ValueError(f"{where}: field {name}: {'; '.join(errors)}")


def load_patterns(*paths: Optional[Path]) -> list[Pattern]:
    """Load pattern files in the order given; order inside each file is kept."""
    patterns: list[Pattern] = []
    seen: dict[str, Path] = {}
    for path in paths:
        if path is None:
            continue
        path = Path(path)
        entries = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        for entry in entries:
            p = Pattern(**entry)
            if p.id in seen:
                raise ValueError(f"pattern {p.id} in {path} duplicates the one in {seen[p.id]}")
            _validate(p, path)
            seen[p.id] = path
            patterns.append(p)
    return patterns
