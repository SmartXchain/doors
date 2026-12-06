import re
from pathlib import Path

from reqtool.build_requirements import segment
from reqtool.io_csv import read_rows
from reqtool.knowledge import classify_all, heading_map, load_knowledge
from reqtool.models import Requirement, Row
from reqtool.profile import Profile, load_profile

ROOT = Path(__file__).resolve().parent.parent


def req(rid, *lines, title="T", area="Other"):
    return Requirement(req_id=rid, title=title, area=area,
                       lines=[Row(number=i + 1, text=t) for i, t in enumerate(lines)])


def one(r, kind="specification", headings=None, kb=None):
    return classify_all([r], kb or load_knowledge(), kind, headings)[0]


def test_requirement_takes_strongest():
    assert one(req("5.1", "Parts may be painted.", "Parts shall be marked.")).strength == "Mandatory"


def test_lead_in_items_inherit():
    parent = req("5.2.7.1.c", "The radiographic examination shall include the following accept and reject criteria:")
    child = req("5.2.7.1.c.1", "Voids greater than 0.005 inch.")
    out = classify_all([parent, child], load_knowledge(), "specification")
    assert out[1].strength == "Mandatory"


def test_lead_in_within_requirement():
    r = req("5.3", "The drawing shall include the following:", "a. Part number.", "b. Revision.")
    assert [s for _, s in one(r).sentences] == ["Mandatory"] * 3


def test_prohibited_heading_mandatory():
    r = req("C.2.4.3", "Crystals without adequate mounting support.", title="Crystals without adequate mounting support")
    c = one(r, headings={"C.2.4": "Prohibited General Parts"})
    assert c.strength == "Mandatory"
    assert any(f.startswith("mandatory by heading") for f in c.flags)


def test_imperative_steps_mandatory():
    r = req("4.5", "The following test shall be performed.", "Turn the indicator to zero.", "Apply 220 volts.")
    assert [s for _, s in one(r).sentences] == ["Mandatory"] * 3


def test_section_6_shall_capped_and_flagged():
    # A "shall" where the document type says no requirements belong is not dropped:
    # it becomes a Recommendation the engineer must adopt or justify.
    c = one(req("6.2", "The contractor shall note this."), kind="standard")
    assert c.strength == "Recommended"
    assert any("section 6" in f for f in c.flags)


def test_section_2_shall_in_specification_not_informational():
    c = one(req("2.1", "The housing shall be made of aluminum."))
    assert c.strength == "Recommended"
    assert any("section 2" in f for f in c.flags)


def test_section_6_descriptive_stays_descriptive():
    assert one(req("6.3", "The housing is for ground use."), kind="standard").strength == "Descriptive"


def test_handbook_capped():
    assert one(req("4.1", "The fastener shall be torqued."), kind="handbook").strength == "Recommended"


def test_ambiguous_flag():
    assert one(req("5.1", "Fuses shall be suitable for the application.")).flags == ["ambiguous term: suitable"]


def test_kc_suggested_not_on_permissive():
    assert one(req("5.1", "Thickness shall be 0.10 ± 0.01 inch.")).kc_suggestion.startswith("limit or tolerance")
    assert one(req("5.1", "Thickness may be 0.10 ± 0.01 inch.")).kc_suggestion == ""


def test_deliverable_from_cue_then_area():
    assert one(req("5.1", "Parts shall be marked with the CAGE code.")).deliverable == "Marking and identification"
    assert one(req("5.1", "Capacitors shall be derated.", area="Parts list")).deliverable == "Parts list / associated lists"


def test_profile_will_mandatory():
    p = Profile(name="x", strength_words={"Mandatory": ["shall", "must", "will"]})
    c = one(req("5.1", "The contractor will deliver the TDPL."), kb=p.knowledge(load_knowledge()))
    assert c.strength == "Mandatory"


def test_heading_map():
    assert heading_map([Row(number=1, text="C.2.4 Prohibited General Parts."),
                        Row(number=2, text="4 GENERAL REQUIREMENTS")]) == \
        {"C.2.4": "Prohibited General Parts", "4": "GENERAL REQUIREMENTS"}


def test_11991c_counts(capsys):
    profile = load_profile(ROOT / "profiles" / "mil-std-11991c.yaml")
    seg = segment(read_rows(ROOT / "mil-std-11991.csv"), profile)
    out = classify_all(seg.requirements, profile.knowledge(load_knowledge()), profile.document_kind,
                       heading_map(seg.headings))
    shall = re.compile(r"\b(shall|must)\b", re.I)
    dropped = [c.req_id for r, c in zip(seg.requirements, out)
               if shall.search(r.text) and c.strength != "Mandatory" and not any("section" in f for f in c.flags)]
    assert dropped == []
    counts = {}
    for c in out:
        counts[c.strength] = counts.get(c.strength, 0) + 1
    print("strength counts:", counts)
    assert sum(counts.values()) == len(seg.requirements)


def test_lead_in_item_with_weaker_word_stays_mandatory_and_flagged():
    parent = req("5.2.17.3", "Gearing shall be as follows:")
    child = req("5.2.17.3.c", "c. Nonmetallic gears. Nonmetallic gears may be used when they meet load requirements.")
    c = classify_all([parent, child], load_knowledge(), "specification")[1]
    assert c.strength == "Mandatory"
    assert any(f.startswith("lead-in says 'shall'") and "Permissive" in f for f in c.flags)


def test_lead_in_item_with_may_inside_list():
    r = req("3.2.1", "The surfaces shall be free of the following:", "a. Residues which may cause corrosion.")
    c = one(r)
    assert c.strength == "Mandatory"
    assert [st for _, st in c.sentences] == ["Mandatory", "Mandatory"]
    assert any(f.startswith("lead-in says 'shall'") for f in c.flags)


def test_should_beats_may_in_one_sentence():
    assert one(req("3.9", "Parts should be marked where marking may be applied.")).strength == "Recommended"


def test_sentence_mode_classifies_its_sentence():
    r = Requirement(req_id="S-0001", title="t", sentence="Parts may be painted.",
                    lines=[Row(number=1, text="Parts shall be marked. Parts may be"), Row(number=2, text="painted.")])
    assert one(r).strength == "Permissive"
