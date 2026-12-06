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
    ok = ReviewRecord(req_id="A", code="", status="Not applicable", reviewed_by="R")
    assert check_review([ok]) == []
    assert any("Reviewed by" in m for m in check_review([ReviewRecord(req_id="A", code="", status="Not applicable")]))
    assert check_review([ReviewRecord(req_id="A", code="", status="Draft")])
