import pytest

from reqtool.nlp import get_nlp
from reqtool.patterns import load_patterns
from tests.conftest import ROOT

SHARED = ROOT / "patterns" / "shared.yaml"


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


def test_shared_library_loads():
    ids = [p.id for p in load_patterns(SHARED)]
    assert ids[0] == "PROHIBIT_USE"
    assert ids.index("DERATE_FACTOR") < ids.index("DERATE_TABLE")
    assert "GOV_APPROVAL" in ids


def test_order_kept_across_files(tmp_path):
    a = _write(tmp_path, "a.yaml", GOOD.format(id="A1"))
    pats = load_patterns(a, SHARED)
    assert pats[0].id == "A1" and pats[1].id == "PROHIBIT_USE"


def test_duplicate_id_rejected(tmp_path):
    a = _write(tmp_path, "a.yaml", GOOD.format(id="PROHIBIT_USE"))
    with pytest.raises(ValueError, match="PROHIBIT_USE"):
        load_patterns(a, SHARED)


def test_bad_field_rejected(tmp_path):
    a = _write(tmp_path, "a.yaml", GOOD.format(id="X1").replace("part.type", "part.colour"))
    with pytest.raises(ValueError, match="X1"):
        load_patterns(a)


def test_bad_regex_rejected(tmp_path):
    a = _write(tmp_path, "a.yaml", GOOD.format(id="X2").replace("(?P<item>.+)", "(?P<item>"))
    with pytest.raises(ValueError, match="X2"):
        load_patterns(a)


def test_get_nlp_lemma():
    assert [t.lemma_ for t in get_nlp()("capacitors")] == ["capacitor"]
