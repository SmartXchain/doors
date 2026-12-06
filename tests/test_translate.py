import ast

from reqtool.build_requirements import build_requirements
from reqtool.io_csv import read_rows
from reqtool.models import Requirement, Row
from reqtool.patterns import load_patterns
from reqtool.profile import load_profile
from reqtool.translate import PatternTranslator
from reqtool.vocabulary import check_expression
from tests.conftest import FIXTURES, ROOT

REQS = build_requirements(read_rows(FIXTURES / "mil_sample.csv"),
                          load_profile(ROOT / "profiles" / "mil-std-11991c.yaml"))
T = PatternTranslator(load_patterns(ROOT / "patterns" / "shared.yaml"))


def tr(rid):
    return T.translate(next(r for r in REQS if r.req_id == rid))


def req(text, rid="X.1", rationale=()):
    return Requirement(req_id=rid, title="t", lines=[Row(number=1, text=text)],
                       rationale=[Row(number=2, text=t) for t in rationale])


def test_prohibit_use_lemmatized():
    t = tr("C.2.3.3")
    assert t.type == "Data check"
    assert t.translated_by == "PROHIBIT_USE"
    assert 'part.type == "aluminum electrolytic capacitor"' in t.code


def test_zinc_threshold_with_gov_modifier():
    t = tr("C.3.4.11")
    assert t.translated_by == "PROHIBIT_ABOVE_PCT+GOV_APPROVAL"
    assert 'material.pct["zinc"] > 20' in t.code
    assert "unless = government_approval" in t.code


def test_lead_alias():
    assert 'material.pct["lead"] < 3' in tr("C.3.4.1").code


def test_age_limit():
    assert "part.date_code_age_years > 5" in tr("C.2.1.6").code


def test_evidence():
    t = tr("4.4.1")
    assert t.type == "Evidence"
    assert t.code.startswith('evidence("4.4.1",')


def test_unmatched_is_manual():
    t = T.translate(req("The widget shall be blue."))
    assert t.code == 'manual("X.1")'
    assert t.type == "Needs manual translation"
    assert t.translated_by == "manual"


def _kwargs(code):
    call = ast.parse(code, mode="eval").body
    return {k.arg: ast.unparse(k.value) for k in call.keywords}


def test_code_is_valid_python_and_fields_known():
    for r in REQS:
        t = T.translate(r)
        for value in _kwargs(t.code).values():
            assert check_expression(value) == [], (r.req_id, t.code)


def test_quotes_escaped():
    t = T.translate(req('Use of 12" connectors \\ adapters.'))
    call = ast.parse(t.code, mode="eval").body
    compare = call.keywords[1].value.values[0]
    assert compare.comparators[0].value == '12" connector \\ adapter'


def test_deterministic():
    assert [T.translate(r) for r in REQS] == [T.translate(r) for r in REQS]


def test_rationale_not_translated():
    t = T.translate(req("Parts shall be good.", rationale=["Use of vacuum tubes."]))
    assert t.code == 'manual("X.1")'


def test_derate_factor_beats_table():
    t = T.translate(req("Resistors shall be derated by multiplying the rated power by 0.5 (see TABLE A-IV)."))
    assert t.translated_by == "DERATE_FACTOR"
    assert "part.rated_stress * 0.5" in t.code


def test_derate_requires_lemma():
    t = T.translate(req("Values are listed in TABLE A-IV."))
    assert t.translated_by == "manual"


# --- Final review fixes -------------------------------------------------------
def test_permission_is_not_a_prohibition():
    assert T.translate(req("Use of double emulsion film is optional.")).code == 'manual("X.1")'
    assert T.translate(req("Use of these wires in any other application requires prior approval.")).code \
        == 'manual("X.1")'


def test_participle_item_still_prohibited():
    t = T.translate(req("Use of non-hermetically sealed plastic film capacitors."))
    assert t.translated_by == "PROHIBIT_USE"


def test_percent_needs_a_real_element():
    assert T.translate(req("Failure rate shall not exceed 0.1% per 1000 hours.")).translated_by.startswith("manual")


def test_earlier_sentence_wins():
    t = T.translate(req("Silver-plated wire that has less than 40 micro inches of silver. "
                        "Store spools at less than 50% moisture."))
    assert t.translated_by.startswith("MIN_THICKNESS")


def test_partial_translation_flagged():
    t = T.translate(req("Use of lead. The supplier shall keep records of every lot."))
    assert t.translated_by == "PROHIBIT_USE+PARTIAL"
    assert "# NOTE" in t.code
    ast.parse(t.code, mode="eval")


def test_newline_in_capture_is_valid_python():
    t = T.translate(req('Use of 12" connectors\nand widgets.'))
    ast.parse(t.code, mode="eval")


def test_sentence_mode_uses_sentence():
    r = Requirement(req_id="S-0001", title="t", sentence="Use of vacuum tubes.",
                    lines=[Row(number=1, text="Blah. Use of vacuum"), Row(number=2, text="tubes. More.")])
    assert T.translate(r).translated_by == "PROHIBIT_USE"
