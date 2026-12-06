from reqtool.build_requirements import build_requirements
from reqtool.io_csv import read_rows
from reqtool.models import Row
from reqtool.profile import Profile, load_profile
from tests.conftest import FIXTURES, ROOT

MIL = load_profile(ROOT / "profiles" / "mil-std-11991c.yaml")
ROWS = read_rows(FIXTURES / "mil_sample.csv")
REQS = build_requirements(ROWS, MIL)


def by_id(reqs, rid):
    return next(r for r in reqs if r.req_id == rid)


def test_multi_row_requirement_keeps_rows():
    zinc = by_id(REQS, "C.3.4.11")
    assert zinc.title == "Zinc or Zinc Alloys"
    assert [r.number for r in zinc.lines] == [7102, 7103, 7104]
    assert zinc.rationale[0].number == 7105


def test_no_space_after_title_period():
    tin = by_id(REQS, "C.3.4.1")
    assert tin.title == "Lead-free Tin Alloy"
    assert tin.text.startswith("Tin alloy coatings")


def test_footer_and_toc_removed():
    for r in REQS:
        assert "assist.dla.mil" not in r.text
        assert all("assist.dla.mil" not in x.text for x in r.rationale)
        assert 536 not in r.rows


def test_row_numbers_never_renumbered():
    original = {r.number: r.text for r in ROWS}
    for req in REQS:
        for i, line in enumerate(req.lines + req.rationale):
            assert line.number in original
            if i == 0:
                assert original[line.number].endswith(line.text)
            else:
                assert original[line.number] == line.text


def test_duplicate_ids_get_suffix():
    rows = [Row(number=1, text="C.2.5.5 First. x shall y"), Row(number=2, text="C.2.5.5 Second. z")]
    assert [r.req_id for r in build_requirements(rows, MIL)] == ["C.2.5.5", "C.2.5.5-b"]


def test_heading_ends_requirement():
    rows = [Row(number=1, text="A.1.1 Thing. Parts shall be red."),
            Row(number=2, text="B.1 SCOPE"),
            Row(number=3, text="more words")]
    reqs = build_requirements(rows, MIL)
    assert [r.number for r in reqs[0].lines] == [1]


def test_title_only_heading_dropped():
    rows = [Row(number=1, text="C.2.2 Prohibited Microcircuits and Semiconductors."),
            Row(number=2, text="C.2.2.1 Microcircuits. Microcircuits not equivalent.")]
    assert [r.req_id for r in build_requirements(rows, MIL)] == ["C.2.2.1"]


def test_out_of_scope_dropped():
    rows = [Row(number=1, text="3.1 Approved supplier. A supplier that is approved.")]
    assert build_requirements(rows, MIL) == []


def test_area_assigned():
    assert by_id(REQS, "C.3.4.11").area == "Prohibited materials"
    assert by_id(REQS, "4.4.1").area == "Other"


def test_sentence_mode():
    rows = [Row(number=10, text="The supplier shall use red"),
            Row(number=11, text="paint. Blue is nice. Parts must be"),
            Row(number=12, text="labelled.")]
    reqs = build_requirements(rows, Profile(name="s", mode="sentence"))
    assert [r.req_id for r in reqs] == ["S-0001", "S-0002"]
    assert reqs[0].rows == [10, 11]
    assert reqs[1].rows == [11, 12]
    assert reqs[0].text == "The supplier shall use red paint."
    assert reqs[1].text == "Parts must be labelled."


def test_titled_subitems_split():
    p = MIL.model_copy(update={"subitem_regex": r"^(?P<id>[a-z])\.\s+(?P<title>[A-Z][^.]{0,80}?)\.\s+(?P<rest>\S.*)$"})
    rows = [Row(number=1, text="5.2.17.8 Fastener Hardware. Fasteners shall be as follows:"),
            Row(number=2, text="a. Fastening of soft materials. The mounting shall be"),
            Row(number=3, text="(1) A through-screw."),
            Row(number=4, text="b. Logos or trademarks that do not match."),
            Row(number=5, text="c. Flat washers. Flat washers shall be used.")]
    reqs = build_requirements(rows, p)
    assert [r.req_id for r in reqs] == ["5.2.17.8", "5.2.17.8.a", "5.2.17.8.c"]
    assert [x.number for x in reqs[1].lines] == [2, 3, 4]
    assert reqs[1].title == "Fastening of soft materials"
    assert reqs[2].area == MIL.area_for("5.2.17.8")
