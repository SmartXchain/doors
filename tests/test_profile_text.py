from pathlib import Path

import pytest

from reqtool.knowledge import load_knowledge
from reqtool.profile import check_profile, load_profile, next_revision, profile_from_yaml
from tests.conftest import ROOT

PROFILES = ROOT / "profiles"


def test_profile_from_yaml_matches_file():
    path = PROFILES / "mil-std-11991c.yaml"
    assert profile_from_yaml(path.read_text(encoding="utf-8"), PROFILES).model_dump() == load_profile(path).model_dump()


def test_unknown_key_rejected():
    with pytest.raises(ValueError, match="id_regx"):
        profile_from_yaml("name: x\nid_regx: '^a'\n", PROFILES)


def test_not_a_mapping_rejected():
    with pytest.raises(ValueError):
        profile_from_yaml("- a\n- b\n", PROFILES)


def test_check_profile_reports_all():
    p = profile_from_yaml(Path(PROFILES / "generic.yaml").read_text(), PROFILES)
    p = p.model_copy(update={"heading_regex": "(", "strength_words": {"Mandatory": ["will"]}})
    problems = check_profile(p, load_knowledge())
    assert len(problems) == 2
    assert any(m.startswith("heading_regex:") for m in problems)
    assert any(m.startswith("strength_words:") for m in problems)


def test_check_profile_ok_for_seeds():
    for f in PROFILES.glob("*.yaml"):
        assert check_profile(load_profile(f), load_knowledge()) == []


@pytest.mark.parametrize("rev,nxt", [("-", "A"), ("A", "B"), ("Z", "AA"), ("AZ", "BA"), ("ZZ", "AAA")])
def test_next_revision(rev, nxt):
    assert next_revision(rev) == nxt


def test_revision_field_default_blank():
    assert load_profile(PROFILES / "generic.yaml").revision == ""
