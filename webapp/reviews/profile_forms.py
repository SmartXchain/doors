"""The create / edit profile form: one text box per setting, checked before anything is saved."""
from __future__ import annotations

import re

import yaml
from django import forms
from django.conf import settings as dj
from pydantic import ValidationError

from reqtool.models import AREAS
from reqtool.profile import Profile as ProfileSettings, check_profile
from reviews.models import Profile

NAME_RX = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RESERVED = {"new"}   # /profiles/new/ is the create page
UNSHOWN = ("requirement_words", "nonmandatory_words")   # kept from the base revision, no box
LIST_KEYS = ("remove_regexes", "include_prefixes", "exclude_prefixes")
TEXT = {"class": "form-control font-monospace", "spellcheck": "false"}


def _area(text: str) -> forms.CharField:
    return forms.CharField(required=False, widget=forms.Textarea(attrs={**TEXT, "rows": 3}))


def _patterns_choices(current: str | None) -> list[tuple[str, str]]:
    files = sorted(p.name for p in (dj.REPO_ROOT / "patterns").glob("*.yaml") if p.name != "shared.yaml")
    choices = [("", "— none —")] + [(f"../patterns/{f}", f) for f in files]
    if current and current not in dict(choices):
        choices.append((current, current))
    return choices


def patterns_problem(profile: ProfileSettings) -> str | None:
    """Why the profile's patterns file cannot be used, or None."""
    path = profile.patterns_path
    if path is None:
        return None
    root = (dj.REPO_ROOT / "patterns").resolve()
    path = path.resolve()
    if path.parent != root or path.suffix != ".yaml":
        return "Choose a patterns file from the patterns folder"
    if not path.is_file():
        return f"{path.name} is not in the patterns folder"
    return None


class ProfileForm(forms.Form):
    name = forms.CharField(required=False, max_length=100, widget=forms.TextInput(attrs={"class": "form-control"}))
    document_kind = forms.ChoiceField(choices=[(k, k) for k in ("specification", "standard", "handbook")],
                                      widget=forms.Select(attrs={"class": "form-select"}))
    mode = forms.ChoiceField(choices=[("numbered", "numbered"), ("sentence", "sentence")],
                             widget=forms.Select(attrs={"class": "form-select"}))
    id_regex = forms.CharField(required=False, widget=forms.TextInput(attrs=TEXT))
    subitem_regex = forms.CharField(required=False, widget=forms.TextInput(attrs=TEXT))
    heading_regex = forms.CharField(required=False, widget=forms.TextInput(attrs=TEXT))
    remove_regexes = _area("")
    toc_regex = forms.CharField(required=False, widget=forms.TextInput(attrs=TEXT))
    rationale_regex = forms.CharField(required=False, widget=forms.TextInput(attrs=TEXT))
    include_prefixes = _area("")
    exclude_prefixes = _area("")
    area_rules = _area("")
    strength_words = _area("")
    patterns_file = forms.ChoiceField(required=False, widget=forms.Select(attrs={"class": "form-select"}))
    changed_by = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "form-control",
                                                                              "list": "people"}))
    reason = forms.CharField(widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))
    base_rev = forms.CharField(required=False, widget=forms.HiddenInput)
    sample = forms.FileField(required=False, widget=forms.ClearableFileInput(attrs={"class": "form-control",
                                                                                     "accept": ".csv"}))

    def __init__(self, *args, with_name: bool = True, kb=None, action: str = "save", base=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.base = base
        self.with_name = with_name
        self.kb = kb
        self.saving = action == "save"
        if not self.saving:   # trying or suggesting saves nothing: no name, person or reason needed
            for key in ("changed_by", "reason"):
                self.fields[key].required = False
        if not with_name:
            del self.fields["name"]
        # only the files in patterns/ and the stored value: never a posted path
        self.fields["patterns_file"].choices = _patterns_choices(self.initial.get("patterns_file") or "")
        self.settings: ProfileSettings | None = None

    @staticmethod
    def initial_from(p: ProfileSettings) -> dict:
        return {
            "name": p.name, "document_kind": p.document_kind, "mode": p.mode, "id_regex": p.id_regex,
            "subitem_regex": p.subitem_regex, "heading_regex": p.heading_regex,
            "remove_regexes": "\n".join(p.remove_regexes), "toc_regex": p.toc_regex,
            "rationale_regex": p.rationale_regex, "include_prefixes": "\n".join(p.include_prefixes),
            "exclude_prefixes": "\n".join(p.exclude_prefixes),
            "area_rules": "\n".join(f"{r.prefix}: {r.area}" for r in p.area_rules),
            "strength_words": "\n".join(f"{k}: {', '.join(v)}" for k, v in p.strength_words.items()),
            "patterns_file": p.patterns_file or "",
        }

    def clean_name(self):
        name = self.cleaned_data.get("name", "").strip()
        if not self.saving and not name:
            return name
        if not NAME_RX.match(name):
            raise forms.ValidationError("Use lower-case letters, digits and dashes, e.g. acme-spec")
        if name in RESERVED:
            raise forms.ValidationError(f"{name!r} is reserved; choose another name")
        if Profile.objects.filter(name=name).exists():
            raise forms.ValidationError(f"A profile named {name} already exists")
        return name

    def clean_reason(self):
        reason = self.cleaned_data.get("reason", "").strip()
        if not reason and self.saving:
            raise forms.ValidationError("Give a reason for the change")
        return reason

    def clean_changed_by(self):
        from reviews.services import people_problem
        name = self.cleaned_data.get("changed_by", "").strip()
        problem = people_problem(name, {"Engineer", "Both"})
        if problem:
            raise forms.ValidationError(problem)
        return name

    def _lines(self, key: str) -> list[str]:
        return [line.strip() for line in self.cleaned_data.get(key, "").splitlines() if line.strip()]

    def clean(self):
        data = super().clean()
        values: dict = {"name": data.get("name") or self.initial.get("name") or "draft"}
        for key in ("document_kind", "mode", "id_regex", "subitem_regex", "heading_regex", "toc_regex",
                    "rationale_regex"):
            values[key] = data.get(key, "") or ""
        for key in LIST_KEYS:
            values[key] = self._lines(key)
        rules = []
        for line in self._lines("area_rules"):
            prefix, _, area = line.partition(":")
            if not prefix.strip() or area.strip() not in AREAS:
                self.add_error("area_rules", f"{line!r}: write \"prefix: area\" with area one of {', '.join(AREAS)}")
                continue
            rules.append({"prefix": prefix.strip(), "area": area.strip()})
        values["area_rules"] = rules
        words = {}
        for line in self._lines("strength_words"):
            strength, sep, rest = line.partition(":")
            if not sep:
                self.add_error("strength_words", f"{line!r}: write \"Strength: word, word\"")
                continue
            words[strength.strip()] = [w.strip().lower() for w in rest.split(",") if w.strip()]
        values["strength_words"] = words
        values["patterns_file"] = data.get("patterns_file") or None
        if self.base is not None:
            for key in UNSHOWN:
                if key in self.base.model_fields_set:
                    values[key] = getattr(self.base, key)
        if self.errors:
            return data
        try:
            profile = ProfileSettings(**values)
        except ValidationError as exc:
            for err in exc.errors():
                key = str(err["loc"][0]) if err["loc"] else None
                self.add_error(key if key in self.fields else None, err["msg"])
            return data
        profile._base_dir = dj.REPO_ROOT / "profiles"
        problem = patterns_problem(profile)
        if problem:
            self.add_error("patterns_file", problem)
        for problem in check_profile(profile, self.kb):
            key, _, msg = problem.partition(": ")
            key = re.sub(r"\[\d+\]$", "", key)
            self.add_error(key if key in self.fields else None, problem if key not in self.fields else msg)
        if not self.errors:
            self.settings = profile
        return data

    def to_yaml(self) -> str:
        """The settings as YAML: model field order, defaults left out (name always kept)."""
        p = self.settings
        defaults = ProfileSettings(name=p.name)
        out = {}
        for key in ProfileSettings.model_fields:
            if key == "revision" or (key in UNSHOWN and key not in p.model_fields_set):
                continue
            value = getattr(p, key)
            if key != "name" and value == getattr(defaults, key):
                continue
            out[key] = [r.model_dump() for r in value] if key == "area_rules" else value
        return yaml.safe_dump(out, sort_keys=False, allow_unicode=True, width=1000)
