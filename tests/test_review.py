import pytest

from reqtool.build_requirements import build_requirements
from reqtool.io_csv import read_review_csv, read_rows, write_review_csv
from reqtool.models import REVIEW_COLUMNS, ReviewRecord
from reqtool.patterns import load_patterns
from reqtool.profile import load_profile
from reqtool.review import check_review, to_review_records
from reqtool.translate import PatternTranslator
from tests.conftest import FIXTURES, ROOT

REQS = build_requirements(read_rows(FIXTURES / "mil_sample.csv"),
                          load_profile(ROOT / "profiles" / "mil-std-11991c.yaml"))
T = PatternTranslator(load_patterns(ROOT / "patterns" / "shared.yaml"))
RECORDS = to_review_records(REQS, [T.translate(r) for r in REQS])


def test_source_text_has_row_numbers():
    rec = next(r for r in RECORDS if r.req_id == "C.3.4.11")
    assert rec.source_text.startswith("7102: Zinc or zinc alloys")
    assert "\n7105: Rationale:" in rec.source_text
    assert rec.source_rows.startswith("7102-71")
    assert rec.area == "Prohibited materials"
    assert rec.translated_by == "PROHIBIT_ABOVE_PCT+GOV_APPROVAL"


def test_round_trip_multiline(tmp_path):
    p = tmp_path / "r.csv"
    recs = [r.model_copy(update={"notes": 'He said "ok",\nthen left'}) for r in RECORDS]
    write_review_csv(p, recs)
    assert read_review_csv(p) == recs
    assert p.read_bytes().startswith(b"\xef\xbb\xbf")


def test_check_review_clean():
    assert check_review(RECORDS) == []


def test_check_review_flags():
    bad = [
        ReviewRecord(req_id="A", code='manual("A")', status="Approved", reviewed_by="x"),
        ReviewRecord(req_id="B", code="rule(", status="Draft"),
        ReviewRecord(req_id="C", code='rule("C",\n  fail_if = part.colour == 1)', status="Draft"),
        ReviewRecord(req_id="D", code='manual("D")', status="Done"),
        ReviewRecord(req_id="E", code='manual("E")', status="Reviewed"),
    ]
    msgs = check_review(bad)
    assert [m.split(":")[0] for m in msgs] == ["A", "B", "C", "D", "E"]
    assert "Approved by" in msgs[0] and "part.colour" in msgs[2] and "Reviewed by" in msgs[4]


def test_wrong_columns_rejected(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("req_id,title\nA,b\n", encoding="utf-8")
    with pytest.raises(ValueError, match="columns"):
        read_review_csv(p)


def test_header_is_review_columns(tmp_path):
    p = tmp_path / "r.csv"
    write_review_csv(p, RECORDS[:1])
    assert p.read_text(encoding="utf-8-sig").splitlines()[0] == ",".join(REVIEW_COLUMNS)


def test_check_review_against_current_text():
    saved = [ReviewRecord(req_id="A", source_text="1: old words", code='manual("A")',
                          status="Approved", reviewed_by="r", approved_by="a")]
    current = [ReviewRecord(req_id="A", source_text="1: new words", code='manual("A")')]
    msgs = check_review(saved, current=current)
    assert msgs and "text changed" in msgs[0]


def test_rule_without_fail_if_refused():
    for code in ('rule("A", applies_to = ["material"])', 'rule("A", fail_iff = part.type == "x")',
                 'rule("A", material.pct["zinc"] > 5)'):
        msgs = check_review([ReviewRecord(req_id="A", code=code)])
        assert msgs and "fail_if" in msgs[0], code


def test_not_applicable_allows_blank_code_and_needs_reviewer():
    ok = ReviewRecord(req_id="A", code="", status="Reviewed", reviewed_by="R",
                      applicability="Not applicable", na_justification="No flight hardware.")
    assert check_review([ok]) == []
    no_name = ok.model_copy(update={"reviewed_by": ""})
    assert any("Reviewed by" in m for m in check_review([no_name]))
    assert check_review([ReviewRecord(req_id="A", code="", status="Draft")])


def _rec(**kw):
    base = dict(req_id="A", code='manual("A")', status="Approved", reviewed_by="R. Lee", approved_by="J. Smith")
    base.update(kw)
    return ReviewRecord(**base)


def test_check_review_independence():
    msgs = check_review([_rec(approved_by=" r. lee ")])
    assert any("Approved by must be a different person from Reviewed by (independent approval)" in m for m in msgs)
    assert check_review([_rec()]) == []


def test_check_review_na_justification():
    na = _rec(code="", type="Informational", applicability="Not applicable", status="Reviewed", approved_by="")
    assert any("Not applicable needs a justification" in m for m in check_review([na]))
    assert check_review([na.model_copy(update={"na_justification": "Not a flight item."})]) == []


def test_check_review_recommendation_not_approved_manual():
    msgs = check_review([_rec(type="Recommendation")])
    assert any("a Recommendation must be adopted" in m for m in msgs)


def test_check_review_blank_code_informational_ok():
    assert check_review([_rec(code="", type="Informational")]) == []
    assert check_review([_rec(code="", type="Needs manual translation")]) != []


def test_review_columns_appended():
    assert REVIEW_COLUMNS[:15] == ["req_id", "title", "source_rows", "source_text", "area", "type",
                                   "translated_by", "categories", "code", "status", "reviewed_by",
                                   "reviewed_date", "approved_by", "approved_date", "notes"]
    assert REVIEW_COLUMNS[15:25] == ["document_type", "strength", "applicability", "na_justification",
                                   "key_characteristic", "kc_note", "kc_owner", "deliverable", "flags", "kb_version"]


def test_new_version_columns(tmp_path):
    assert REVIEW_COLUMNS[-3:] == ["profile", "profile_rev", "data_version"]
    import csv
    old = REVIEW_COLUMNS[:-3]
    p = tmp_path / "r.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(old)
        rec = ReviewRecord(req_id="1.1", code='evidence("1.1")', type="Evidence").model_dump()
        w.writerow([rec[c] for c in old])
    recs = read_review_csv(p)
    assert recs[0].profile_rev == ""
    assert check_review(recs) == []
