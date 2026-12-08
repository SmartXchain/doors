"""Specification profiles: everything that differs between customer specs."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, PrivateAttr, ValidationError


class AreaRule(BaseModel):
    prefix: str
    area: str


def _prefix_match(req_id: str, prefix: str) -> bool:
    return req_id == prefix or req_id.startswith(prefix + ".")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    revision: str = ""                                          # set in files exported from the site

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


def check_profile(profile: Profile, kb=None) -> list[str]:
    """Every problem with a profile's settings, as "<key>: <problem>"; empty list = OK."""
    problems: list[str] = []

    def rx(key: str, pattern: str, groups: set[str] = frozenset()):
        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            problems.append(f"{key}: invalid regular expression {pattern!r}: {exc}")
            return
        missing = set(groups) - set(compiled.groupindex)
        if missing:
            problems.append(f"{key}: needs named groups {sorted(missing)} (e.g. (?P<id>...))")

    if profile.mode == "numbered":
        rx("id_regex", profile.id_regex, {"id", "rest"})
    if profile.subitem_regex:
        rx("subitem_regex", profile.subitem_regex, {"id", "rest"})
    for key in ("heading_regex", "toc_regex", "rationale_regex"):
        if getattr(profile, key):
            rx(key, getattr(profile, key))
    for i, pattern in enumerate(profile.remove_regexes):
        rx(f"remove_regexes[{i}]", pattern)
    if kb is not None:
        try:
            profile.knowledge(kb)
        except ValueError as exc:
            problems.append(str(exc) if str(exc).startswith("strength_words") else f"strength_words: {exc}")
    return problems


def profile_from_yaml(text: str, base_dir: Path) -> Profile:
    """A profile from YAML text; ValueError naming the setting when it is not valid."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"profile is not valid YAML: {exc}") from None
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("profile must be a set of 'key: value' settings")
    try:
        profile = Profile(**data)
    except ValidationError as exc:
        first = exc.errors()[0]
        key = ".".join(str(x) for x in first["loc"]) or "profile"
        raise ValueError(f"{key}: {first['msg']}") from None
    profile._base_dir = Path(base_dir)
    problems = check_profile(profile)
    if problems:
        raise ValueError(f"profile key {problems[0]}")
    return profile


def next_revision(rev: str) -> str:
    """Drawing-style revision after `rev`: - -> A, Z -> AA, AZ -> BA, ZZ -> AAA."""
    if rev in ("", "-"):
        return "A"
    letters = [ord(c) - 64 for c in rev.upper()]
    i = len(letters) - 1
    while i >= 0 and letters[i] == 26:
        letters[i] = 1
        i -= 1
    if i < 0:
        letters.insert(0, 1)
    else:
        letters[i] += 1
    return "".join(chr(n + 64) for n in letters)


def load_profile(path: Path) -> Profile:
    path = Path(path)
    return profile_from_yaml(path.read_text(encoding="utf-8"), path.parent)
