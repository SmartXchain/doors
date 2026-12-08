import ast

from django.test import SimpleTestCase

from translator.build_requirements import build_requirements, segment
from translator.io_csv import read_rows
from translator.knowledge import classify_all, heading_map, load_knowledge
from translator.paths import PROFILES_DIR, SHARED_PATTERNS
from translator.patterns import load_patterns
from translator.profile import load_profile
from translator.records import Requirement, Row
from translator.tests.support import FIXTURES
from translator.translate import PatternTranslator
from translator.vocabulary import check_expression


_PROFILE = load_profile(PROFILES_DIR / "mil-std-11991c.yaml")
_SEG = segment(read_rows(FIXTURES / "mil_sample.csv"), _PROFILE)
REQS = _SEG.requirements
KB = load_knowledge()
# The sample omits the appendix headings of the full document; supply them as the full file has them.
_HEADINGS = {**heading_map(_SEG.headings), "C.2": "PROHIBITED PARTS REQUIREMENTS",
             "C.3": "PROHIBITED MATERIALS REQUIREMENTS", "C.4": "PROHIBITED PROCESSES REQUIREMENTS"}
CLS = {c.req_id: c for c in classify_all(REQS, KB, _PROFILE.document_kind, _HEADINGS)}
T = PatternTranslator(load_patterns(SHARED_PATTERNS))
# Single items in these tests stand in for list items under a "Prohibited ..." heading.
PROHIBITED = {"X": "Prohibited items"}


def tr(rid):
    r = next(r for r in REQS if r.req_id == rid)
    return T.translate(r, CLS[rid])


class _ProhibitedSection:
    """Translate single test items as if listed under a prohibition heading."""

    def translate(self, r):
        return T.translate(r, classify_all([r], KB, "specification", PROHIBITED)[0])


def req(text, rid="X.1", rationale=()):
    return Requirement(req_id=rid, title="t", lines=[Row(number=1, text=text)],
                       rationale=[Row(number=2, text=t) for t in rationale])


P = _ProhibitedSection()


def _kwargs(code):
    call = ast.parse(code, mode="eval").body
    return {k.arg: ast.unparse(k.value) for k in call.keywords}


def _r(rid, *lines):
    return Requirement(req_id=rid, title="T", lines=[Row(number=i + 1, text=t) for i, t in enumerate(lines)])


ZINC = ["Zinc or zinc alloys with greater than 20% zinc,",
        "including plating. If approved by the Government for specific applications zinc plating shall have",
        "a Type II supplementary treatment."]


class TranslateTests(SimpleTestCase):
    def test_prohibit_use_lemmatized(self):
        t = tr("C.2.3.3")
        assert t.type == "Data check"
        assert t.translated_by == "PROHIBIT_USE"
        assert 'part.type == "aluminum electrolytic capacitor"' in t.code

    def test_zinc_threshold_with_gov_modifier(self):
        t = tr("C.3.4.11")
        assert t.translated_by == "PROHIBIT_ABOVE_PCT+GOV_APPROVAL"
        assert 'material.pct["zinc"] > 20' in t.code
        assert "unless = government_approval" in t.code

    def test_lead_alias(self):
        assert 'material.pct["lead"] < 3' in tr("C.3.4.1").code

    def test_age_limit(self):
        assert "part.date_code_age_years > 5" in tr("C.2.1.6").code

    def test_evidence(self):
        t = tr("4.4.1")
        assert t.type == "Evidence"
        assert t.code.startswith('evidence("4.4.1",')

    def test_unmatched_is_manual(self):
        t = P.translate(req("The widget shall be blue."))
        assert t.code == 'manual("X.1")'
        assert t.type == "Needs manual translation"
        assert t.translated_by == "manual"

    def test_code_is_valid_python_and_fields_known(self):
        for r in REQS:
            t = T.translate(r, CLS[r.req_id])
            if not t.code:
                continue   # Informational: no code
            for value in _kwargs(t.code).values():
                assert check_expression(value) == [], (r.req_id, t.code)

    def test_quotes_escaped(self):
        t = P.translate(req('Use of 12" connectors \\ adapters.'))
        call = ast.parse(t.code, mode="eval").body
        compare = call.keywords[1].value.values[0]
        assert compare.comparators[0].value == '12" connector \\ adapter'

    def test_deterministic(self):
        assert [T.translate(r) for r in REQS] == [T.translate(r) for r in REQS]

    def test_rationale_not_translated(self):
        t = P.translate(req("Parts shall be good.", rationale=["Use of vacuum tubes."]))
        assert t.code == 'manual("X.1")'

    def test_derate_factor_beats_table(self):
        t = P.translate(req("Resistors shall be derated by multiplying the rated power by 0.5 (see TABLE A-IV)."))
        assert t.translated_by == "DERATE_FACTOR"
        assert "part.rated_stress * 0.5" in t.code

    def test_derate_requires_lemma(self):
        t = P.translate(req("Values are listed in TABLE A-IV."))
        assert t.translated_by == "manual"

    # --- Final review fixes -------------------------------------------------------
    def test_permission_is_not_a_prohibition(self):
        optional = P.translate(req("Use of double emulsion film is optional."))
        assert (optional.type, optional.code) == ("Informational", "")   # "is optional" is Permissive
        assert P.translate(req("Use of these wires in any other application requires prior approval.")).code \
            == 'manual("X.1")'

    def test_participle_item_still_prohibited(self):
        t = P.translate(req("Use of non-hermetically sealed plastic film capacitors."))
        assert t.translated_by == "PROHIBIT_USE"

    def test_percent_needs_a_real_element(self):
        assert P.translate(req("Failure rate shall not exceed 0.1% per 1000 hours.")).translated_by.startswith("manual")

    def test_earlier_sentence_wins(self):
        t = P.translate(req("Silver-plated wire that has less than 40 micro inches of silver. "
                            "Store spools at less than 50% moisture."))
        assert t.translated_by.startswith("MIN_THICKNESS")

    def test_partial_translation_flagged(self):
        t = P.translate(req("Use of lead. The supplier shall keep records of every lot."))
        assert t.translated_by == "PROHIBIT_USE+PARTIAL"
        assert "# NOTE" in t.code
        ast.parse(t.code, mode="eval")

    def test_newline_in_capture_is_valid_python(self):
        t = P.translate(req('Use of 12" connectors\nand widgets.'))
        ast.parse(t.code, mode="eval")

    def test_sentence_mode_uses_sentence(self):
        r = Requirement(req_id="S-0001", title="t", sentence="Use of vacuum tubes.",
                        lines=[Row(number=1, text="Blah. Use of vacuum"), Row(number=2, text="tubes. More.")])
        cls = classify_all([r], KB, "specification", {"S-0001": "Prohibited items"})[0]
        assert T.translate(r, cls).translated_by == "PROHIBIT_USE"

    def test_informational_blank_code(self):
        t = T.translate(_r("9.1", "Parts may be straightened at room temperature."))
        assert (t.type, t.code, t.strength, t.translated_by) == ("Informational", "", "Permissive", "strength:Permissive")

    def test_recommendation_manual(self):
        t = T.translate(_r("9.2", "Bonding should conform to MIL-HDBK-83377."))
        assert (t.type, t.code, t.strength) == ("Recommendation", 'manual("9.2")', "Recommended")

    def test_partial_counts_mandatory_only(self):
        assert T.translate(_r("9.3", *ZINC, "Parts may be painted.")).translated_by == "PROHIBIT_ABOVE_PCT+GOV_APPROVAL"
        assert "PARTIAL" in T.translate(_r("9.4", *ZINC, "Each part shall be weighed before shipment.")).translated_by

    def test_should_note_in_mandatory(self):
        t = T.translate(_r("9.5", *ZINC, "Parts should be painted grey."))
        assert t.code.startswith("rule(")
        assert "# NOTE: recommended (should) sentence not translated; adopt or justify" in t.code
        assert "PARTIAL" not in t.translated_by
        ast.parse(t.code, mode="eval")

    def test_pattern_on_descriptive_text_translated_and_flagged(self):
        r = req("Use of PVC insulation.", rid="Q.1")
        t = T.translate(r, classify_all([r], KB, "specification")[0])
        assert t.translated_by == "PROHIBIT_USE"
        assert t.strength == "Mandatory"
        assert any(f.startswith("mandatory by pattern PROHIBIT_USE") for f in t.flags)

    def test_descriptive_without_pattern_informational(self):
        r = req("The supplier is a division of ACME.", rid="Q.2")
        assert T.translate(r, classify_all([r], KB, "specification")[0]).type == "Informational"

    def test_pattern_on_capability_text_translated_and_flagged(self):
        # MIL-STD-11991C C.2.5.3: a restriction worded with "can" under a prohibited-items list
        r = req("Use of lock washers. Lock Washers can be used only as described in section 5.", rid="Q.3")
        cls = classify_all([r], KB, "specification")[0]
        assert cls.strength == "Capability"
        t = T.translate(r, cls)
        assert t.translated_by.startswith("PROHIBIT_USE")
        assert t.strength == "Mandatory"
        assert any(f.startswith("mandatory by pattern PROHIBIT_USE") and "Capability" in f for f in t.flags)

    def test_permissive_text_with_pattern_stays_informational(self):
        r = req("Use of PVC insulation. PVC may be used.", rid="Q.4")
        assert T.translate(r, classify_all([r], KB, "specification")[0]).type == "Informational"
