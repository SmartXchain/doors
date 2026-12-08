from pathlib import Path

from translator.paths import PROFILES_DIR
from translator.profile import AreaRule, Profile, load_profile
from translator.tests.support import TempDirTestCase


def _write(tmp_path, body):
    f = tmp_path / "p.yaml"
    f.write_text(body, encoding="utf-8")
    return f


class ProfileTests(TempDirTestCase):
    def test_area_longest_prefix(self):
        p = Profile(name="t", area_rules=[AreaRule(prefix="C", area="Other"),
                                          AreaRule(prefix="C.3", area="Prohibited materials")])
        assert p.area_for("C.3.4.11") == "Prohibited materials"
        assert p.area_for("C.30.1") == "Other"
        assert p.area_for("Z.1") == "Other"

    def test_scope_include_exclude(self):
        p = Profile(name="t", include_prefixes=["4", "5", "A"], exclude_prefixes=["A.1"])
        assert p.in_scope("4.4.1")
        assert not p.in_scope("A.1.2")
        assert not p.in_scope("3.1")
        assert Profile(name="t").in_scope("anything")

    def test_load_mil_profile(self):
        p = load_profile(PROFILES_DIR / "mil-std-11991c.yaml")
        assert p.area_for("C.2.3.3") == "Parts list"
        assert p.area_for("C.3.4.11") == "Prohibited materials"

    def test_load_generic_profile(self):
        p = load_profile(PROFILES_DIR / "generic.yaml")
        assert p.mode == "numbered"

    def test_bad_regex_named(self):
        with self.assertRaisesRegex(ValueError, "id_regex"):
            load_profile(_write(self.tmp_path, "name: x\nid_regex: '('\n"))

    def test_id_regex_needs_groups(self):
        with self.assertRaisesRegex(ValueError, "id_regex"):
            load_profile(_write(self.tmp_path, "name: x\nid_regex: '^(\\d+) (.*)$'\n"))

    def test_patterns_path_relative_to_profile(self):
        p = load_profile(_write(self.tmp_path, "name: x\nid_regex: '^(?P<id>\\d+) (?P<rest>.*)$'\npatterns_file: extra.yaml\n"))
        assert p.patterns_path == self.tmp_path / "extra.yaml"
