import os
import re
from io import StringIO

from django.core.management import CommandError, call_command

from translator.io_csv import read_review_csv, write_review_csv
from translator.paths import PROFILES_DIR
from translator.tests.support import EXAMPLE_CSV, FIXTURES, TempDirTestCase


MIL_PROFILE = str(PROFILES_DIR / "mil-std-11991c.yaml")


def run(command: str, *args) -> str:
    """Run a management command and return what it printed."""
    out = StringIO()
    call_command(command, *args, stdout=out)
    return out.getvalue()


class EndToEndTests(TempDirTestCase):
    def translate_sample(self) -> str:
        return run("translate", str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE,
                   "--out", str(self.tmp_path))

    def test_end_to_end_mil(self):
        out = self.translate_sample()
        names = sorted(p.name for p in self.tmp_path.iterdir())
        assert names == ["mil-std-11991c-coverage-report.csv", "mil-std-11991c-requirements-review-initial.csv",
                         "mil-std-11991c-requirements-review.html", "mil-std-11991c-unassigned-rows.csv"]
        recs = read_review_csv(self.tmp_path / "mil-std-11991c-requirements-review-initial.csv")
        zinc = next(r for r in recs if r.req_id == "C.3.4.11")
        assert 'material.pct["zinc"] > 20' in zinc.code
        assert out.startswith("All: 10 requirements")

    def test_end_to_end_acme(self):
        run("translate", str(FIXTURES / "acme_spec.csv"), "--profile", str(FIXTURES / "acme.yaml"),
            "--out", str(self.tmp_path))
        recs = {r.req_id: r for r in read_review_csv(self.tmp_path / "acme-requirements-review-initial.csv")}
        assert recs["REQ-0003"].source_rows == "104;106-107"
        assert recs["REQ-0003"].translated_by == "DERATE_FACTOR"
        assert recs["REQ-0001"].translated_by == "ACME_SHALL_NOT_USE"
        assert 'part.type == "cadmium plating"' in recs["REQ-0001"].code
        assert recs["REQ-0001"].area == "Prohibited materials"
        assert recs["REQ-0002"].translated_by == "PROHIBIT_USE"
        assert all("ACME PROPRIETARY" not in r.source_text for r in recs.values())

    def test_default_profile_and_out(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.tmp_path)
        src = self.tmp_path / "custspec.csv"
        src.write_text("Row,Text\n1,3.1 Paint. The supplier shall paint parts.\n", encoding="utf-8")
        run("translate", str(src))
        assert (self.tmp_path / "out" / "custspec" / "custspec-requirements-review.html").exists()

    def test_suggest_profile(self):
        assert "PREFIX-####" in run("suggest_profile", str(FIXTURES / "acme_spec.csv"))

    def test_check_review_ok_and_problems(self):
        self.translate_sample()
        saved = self.tmp_path / "mil-std-11991c-requirements-review-initial.csv"
        assert run("check_review", str(saved)).strip().endswith("OK")
        text = saved.read_text(encoding="utf-8-sig").replace(",Draft,", ",Approved,", 1)
        saved.write_text(text, encoding="utf-8")
        out = StringIO()
        with self.assertRaisesRegex(CommandError, "problem"):
            call_command("check_review", str(saved), stdout=out)
        assert "Approved by is empty" in out.getvalue()

    def test_unassigned_count_printed(self):
        assert "rows not assigned to any requirement" in self.translate_sample()

    def test_check_review_against(self):
        self.translate_sample()
        initial = self.tmp_path / "mil-std-11991c-requirements-review-initial.csv"
        saved = self.tmp_path / "saved.csv"
        recs = read_review_csv(initial)
        recs = [r.model_copy(update={"source_text": r.source_text.replace("Zinc or zinc", "Brass or zinc"),
                                     "status": "Approved", "reviewed_by": "R", "approved_by": "J"})
                if r.req_id == "C.3.4.11" else r for r in recs]
        write_review_csv(saved, recs)
        assert run("check_review", str(saved)).strip().endswith("OK")
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command("check_review", str(saved), "--against", str(initial), stdout=out)
        assert "text changed" in out.getvalue()

    def test_full_mil_file_checks(self):
        out = run("translate", str(EXAMPLE_CSV), "--profile", MIL_PROFILE, "--out", str(self.tmp_path))
        assert "strength:" in out
        review = self.tmp_path / "mil-std-11991c-requirements-review-initial.csv"
        assert run("check_review", str(review)).strip().endswith("OK")
        recs = read_review_csv(review)
        assert {r.strength for r in recs} >= {"Mandatory", "Descriptive"}
        assert all(r.kb_version == "8" for r in recs)

    def test_version_columns_from_run(self):
        run("translate", str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(self.tmp_path / "a"))
        recs = read_review_csv(self.tmp_path / "a" / "mil-std-11991c-requirements-review-initial.csv")
        assert {r.profile for r in recs} == {"mil-std-11991c"}
        assert {r.profile_rev for r in recs} == {""}
        assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", r.data_version) for r in recs)
        prof = self.tmp_path / "rev.yaml"
        prof.write_text((PROFILES_DIR / "mil-std-11991c.yaml").read_text() + "\nrevision: B\n")
        run("translate", str(FIXTURES / "mil_sample.csv"), "--profile", str(prof), "--out", str(self.tmp_path / "b"))
        recs = read_review_csv(self.tmp_path / "b" / "mil-std-11991c-requirements-review-initial.csv")
        assert {r.profile_rev for r in recs} == {"B"}
