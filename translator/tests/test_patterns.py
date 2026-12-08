
from translator.nlp import get_nlp
from translator.paths import SHARED_PATTERNS
from translator.patterns import load_patterns
from translator.tests.support import TempDirTestCase


SHARED = SHARED_PATTERNS


def _write(tmp_path, name, body):
    f = tmp_path / name
    f.write_text(body, encoding="utf-8")
    return f


GOOD = """
- id: {id}
  kind: data
  regex: '(?i)^use of (?P<item>.+)$'
  fields:
    fail_if: 'part.type == "{{item}}"'
"""


class PatternsTests(TempDirTestCase):
    def test_shared_library_loads(self):
        ids = [p.id for p in load_patterns(SHARED)]
        assert ids[0] == "PROHIBIT_USE"
        assert ids.index("DERATE_FACTOR") < ids.index("DERATE_TABLE")
        assert "GOV_APPROVAL" in ids

    def test_order_kept_across_files(self):
        a = _write(self.tmp_path, "a.yaml", GOOD.format(id="A1"))
        pats = load_patterns(a, SHARED)
        assert pats[0].id == "A1" and pats[1].id == "PROHIBIT_USE"

    def test_duplicate_id_rejected(self):
        a = _write(self.tmp_path, "a.yaml", GOOD.format(id="PROHIBIT_USE"))
        with self.assertRaisesRegex(ValueError, "PROHIBIT_USE"):
            load_patterns(a, SHARED)

    def test_bad_field_rejected(self):
        a = _write(self.tmp_path, "a.yaml", GOOD.format(id="X1").replace("part.type", "part.colour"))
        with self.assertRaisesRegex(ValueError, "X1"):
            load_patterns(a)

    def test_bad_regex_rejected(self):
        a = _write(self.tmp_path, "a.yaml", GOOD.format(id="X2").replace("(?P<item>.+)", "(?P<item>"))
        with self.assertRaisesRegex(ValueError, "X2"):
            load_patterns(a)

    def test_get_nlp_lemma(self):
        assert [t.lemma_ for t in get_nlp()("capacitors")] == ["capacitor"]
