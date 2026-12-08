from translator.coverage import coverage_summary, coverage_table, pattern_counts, write_coverage_csv
from translator.records import Requirement, Row, Translation
from translator.tests.support import TempDirTestCase


def _req(rid, area):
    return Requirement(req_id=rid, title="t", lines=[Row(number=1, text="x")], area=area)


REQS = [_req("1", "Parts list"), _req("2", "Parts list"), _req("3", "Other"), _req("4", "Other")]
TRS = [
    Translation(req_id="1", type="Data check", translated_by="PROHIBIT_USE", code=""),
    Translation(req_id="2", type="Needs manual translation", translated_by="manual", code=""),
    Translation(req_id="3", type="Evidence", translated_by="EVIDENCE_PROCEDURE", code=""),
    Translation(req_id="4", type="Data check", translated_by="AGE_LIMIT+GOV_APPROVAL", code=""),
]


class CoverageTests(TempDirTestCase):
    def test_table_rows(self):
        table = coverage_table(REQS, TRS)
        assert [r["area"] for r in table] == ["Parts list", "Other", "All"]
        assert table[0] == {"area": "Parts list", "total": 2, "data_check": 1, "evidence": 0,
                            "needs_manual": 1, "recommendation": 0, "informational": 0, "pct_translated": 50.0}
        assert table[-1] == {"area": "All", "total": 4, "data_check": 2, "evidence": 1,
                             "needs_manual": 1, "recommendation": 0, "informational": 0, "pct_translated": 75.0}

    def test_pattern_counts(self):
        assert pattern_counts(TRS) == {"AGE_LIMIT+GOV_APPROVAL": 1, "EVIDENCE_PROCEDURE": 1,
                                       "PROHIBIT_USE": 1, "manual": 1}

    def test_summary_first_line(self):
        s = coverage_summary(coverage_table(REQS, TRS), pattern_counts(TRS))
        assert s.splitlines()[0] == ("All: 4 requirements, 75.0% translated "
                                     "(2 data check, 1 evidence, 1 need manual translation, 0 recommendation, 0 informational)")

    def test_write_csv(self):
        p = self.tmp_path / "c.csv"
        write_coverage_csv(p, coverage_table(REQS, TRS), pattern_counts(TRS))
        lines = p.read_text(encoding="utf-8-sig").splitlines()
        assert lines[0] == "area,total,data_check,evidence,needs_manual,recommendation,informational,pct_translated"
        assert "" in lines
        assert lines[-1] == "manual,1"
