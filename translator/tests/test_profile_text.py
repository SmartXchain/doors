from pathlib import Path

from django.test import SimpleTestCase

from translator.knowledge import load_knowledge
from translator.paths import PROFILES_DIR
from translator.profile import check_profile, load_profile, next_revision, profile_from_yaml


PROFILES = PROFILES_DIR


class ProfileTextTests(SimpleTestCase):
    def test_profile_from_yaml_matches_file(self):
        path = PROFILES / "mil-std-11991c.yaml"
        assert profile_from_yaml(path.read_text(encoding="utf-8"), PROFILES).model_dump() == load_profile(path).model_dump()

    def test_unknown_key_rejected(self):
        with self.assertRaisesRegex(ValueError, "id_regx"):
            profile_from_yaml("name: x\nid_regx: '^a'\n", PROFILES)

    def test_not_a_mapping_rejected(self):
        with self.assertRaises(ValueError):
            profile_from_yaml("- a\n- b\n", PROFILES)

    def test_check_profile_reports_all(self):
        p = profile_from_yaml(Path(PROFILES / "generic.yaml").read_text(), PROFILES)
        p = p.model_copy(update={"heading_regex": "(", "strength_words": {"Mandatory": ["will"]}})
        problems = check_profile(p, load_knowledge())
        assert len(problems) == 2
        assert any(m.startswith("heading_regex:") for m in problems)
        assert any(m.startswith("strength_words:") for m in problems)

    def test_check_profile_ok_for_seeds(self):
        for f in PROFILES.glob("*.yaml"):
            assert check_profile(load_profile(f), load_knowledge()) == []

    def test_next_revision(self):
        for rev, nxt in [("-", "A"), ("A", "B"), ("Z", "AA"), ("AZ", "BA"), ("ZZ", "AAA")]:
            with self.subTest(rev=rev):
                assert next_revision(rev) == nxt

    def test_revision_field_default_blank(self):
        assert load_profile(PROFILES / "generic.yaml").revision == ""
