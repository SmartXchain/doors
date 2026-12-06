"""Specification profiles: everything that differs between customer specs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, PrivateAttr


class AreaRule(BaseModel):
    prefix: str
    area: str


def _prefix_match(req_id: str, prefix: str) -> bool:
    return req_id == prefix or req_id.startswith(prefix + ".")


class Profile(BaseModel):
    name: str
    mode: Literal["numbered", "sentence"] = "numbered"
    id_regex: str = ""
    heading_regex: str = ""
    subitem_regex: str = ""
    remove_regexes: list[str] = []
    toc_regex: str = r"\.{4,}\s*\d+\s*$"
    rationale_regex: str = r"^Rationale:"
    include_prefixes: list[str] = []
    exclude_prefixes: list[str] = []
    area_rules: list[AreaRule] = []
    requirement_words: list[str] = ["shall", "must", "will"]   # legacy; use strength_words
    nonmandatory_words: list[str] = ["should", "may"]          # legacy; unused
    document_kind: Literal["specification", "standard", "handbook"] = "specification"
    strength_words: dict[str, list[str]] = {}                  # strength -> words, overrides the knowledge base
    patterns_file: Optional[str] = None

    _base_dir: Optional[Path] = PrivateAttr(default=None)

    def area_for(self, req_id: str) -> str:
        best: Optional[AreaRule] = None
        for rule in self.area_rules:
            if _prefix_match(req_id, rule.prefix) and (best is None or len(rule.prefix) > len(best.prefix)):
                best = rule
        return best.area if best else "Other"

    def in_scope(self, req_id: str) -> bool:
        if self.include_prefixes and not any(_prefix_match(req_id, p) for p in self.include_prefixes):
            return False
        return not any(_prefix_match(req_id, p) for p in self.exclude_prefixes)

    def knowledge(self, kb):
        """The knowledge base with this profile's word overrides applied."""
        overrides = dict(self.strength_words)
        if "requirement_words" in self.model_fields_set and "Mandatory" not in overrides:
            mandatory = kb.strength("Mandatory").words
            extra = [w.lower() for w in self.requirement_words if w.lower() not in mandatory]
            if extra:
                overrides["Mandatory"] = list(mandatory) + extra
        return kb.with_overrides(overrides)

    @property
    def patterns_path(self) -> Optional[Path]:
        if not self.patterns_file:
            return None
        base = self._base_dir or Path.cwd()
        return base / self.patterns_file


def _check_regex(key: str, pattern: str) -> re.Pattern:
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"profile key {key}: invalid regular expression {pattern!r}: {exc}") from None


def load_profile(path: Path) -> Profile:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    profile = Profile(**data)
    profile._base_dir = path.parent
    if profile.mode == "numbered":
        compiled = _check_regex("id_regex", profile.id_regex)
        missing = {"id", "rest"} - set(compiled.groupindex)
        if missing:
            raise ValueError(f"profile key id_regex: needs named groups {sorted(missing)} (e.g. (?P<id>...))")
    if profile.subitem_regex:
        compiled = _check_regex("subitem_regex", profile.subitem_regex)
        missing = {"id", "rest"} - set(compiled.groupindex)
        if missing:
            raise ValueError(f"profile key subitem_regex: needs named groups {sorted(missing)}")
    for key in ("heading_regex", "toc_regex", "rationale_regex"):
        if getattr(profile, key):
            _check_regex(key, getattr(profile, key))
    for i, rx in enumerate(profile.remove_regexes):
        _check_regex(f"remove_regexes[{i}]", rx)
    return profile
