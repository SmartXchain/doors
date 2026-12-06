from reqtool.io_csv import read_review_csv
from run import main
from tests.conftest import FIXTURES, ROOT

MIL_PROFILE = str(ROOT / "profiles" / "mil-std-11991c.yaml")


def test_end_to_end_mil(tmp_path, capsys):
    assert main([str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path)]) == 0
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["mil-std-11991c-coverage-report.csv", "mil-std-11991c-requirements-review-initial.csv",
                     "mil-std-11991c-requirements-review.html", "mil-std-11991c-unassigned-rows.csv"]
    recs = read_review_csv(tmp_path / "mil-std-11991c-requirements-review-initial.csv")
    zinc = next(r for r in recs if r.req_id == "C.3.4.11")
    assert 'material.pct["zinc"] > 20' in zinc.code
    assert capsys.readouterr().out.startswith("All: 10 requirements")


def test_end_to_end_acme(tmp_path):
    assert main([str(FIXTURES / "acme_spec.csv"), "--profile", str(FIXTURES / "acme.yaml"),
                 "--out", str(tmp_path)]) == 0
    recs = {r.req_id: r for r in read_review_csv(tmp_path / "acme-requirements-review-initial.csv")}
    assert recs["REQ-0003"].source_rows == "104;106-107"
    assert recs["REQ-0003"].translated_by == "DERATE_FACTOR"
    assert recs["REQ-0001"].translated_by == "ACME_SHALL_NOT_USE"
    assert 'part.type == "cadmium plating"' in recs["REQ-0001"].code
    assert recs["REQ-0001"].area == "Prohibited materials"
    assert recs["REQ-0002"].translated_by == "PROHIBIT_USE"
    assert all("ACME PROPRIETARY" not in r.source_text for r in recs.values())


def test_default_profile_and_out(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "custspec.csv"
    src.write_text("Row,Text\n1,3.1 Paint. The supplier shall paint parts.\n", encoding="utf-8")
    assert main([str(src)]) == 0
    assert (tmp_path / "out" / "custspec" / "custspec-requirements-review.html").exists()


def test_suggest_profile_flag(capsys):
    assert main([str(FIXTURES / "acme_spec.csv"), "--suggest-profile"]) == 0
    assert "PREFIX-####" in capsys.readouterr().out


def test_check_review_exit_codes(tmp_path, capsys):
    main([str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path)])
    saved = tmp_path / "mil-std-11991c-requirements-review-initial.csv"
    assert main(["--check-review", str(saved)]) == 0
    assert capsys.readouterr().out.strip().endswith("OK")
    text = saved.read_text(encoding="utf-8-sig").replace(",Draft,", ",Approved,", 1)
    saved.write_text(text, encoding="utf-8")
    assert main(["--check-review", str(saved)]) == 1
    assert "Approved by is empty" in capsys.readouterr().out


def test_unassigned_count_printed(tmp_path, capsys):
    main([str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path)])
    assert "rows not assigned to any requirement" in capsys.readouterr().out


def test_check_review_against(tmp_path, capsys):
    main([str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path)])
    initial = tmp_path / "mil-std-11991c-requirements-review-initial.csv"
    saved = tmp_path / "saved.csv"
    from reqtool.io_csv import write_review_csv
    recs = read_review_csv(initial)
    recs = [r.model_copy(update={"source_text": r.source_text.replace("Zinc or zinc", "Brass or zinc"),
                                 "status": "Approved", "reviewed_by": "R", "approved_by": "J"})
            if r.req_id == "C.3.4.11" else r for r in recs]
    write_review_csv(saved, recs)
    assert main(["--check-review", str(saved)]) == 0
    capsys.readouterr()
    assert main(["--check-review", str(saved), "--against", str(initial)]) == 1
    assert "text changed" in capsys.readouterr().out


def test_full_mil_file_checks(tmp_path, capsys):
    assert main([str(ROOT / "mil-std-11991.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "strength:" in out
    review = tmp_path / "mil-std-11991c-requirements-review-initial.csv"
    assert main(["--check-review", str(review)]) == 0
    recs = read_review_csv(review)
    assert {r.strength for r in recs} >= {"Mandatory", "Descriptive"}
    assert all(r.kb_version == "8" for r in recs)


def test_version_columns_from_run(tmp_path):
    import re
    assert main([str(FIXTURES / "mil_sample.csv"), "--profile", MIL_PROFILE, "--out", str(tmp_path / "a")]) == 0
    recs = read_review_csv(tmp_path / "a" / "mil-std-11991c-requirements-review-initial.csv")
    assert {r.profile for r in recs} == {"mil-std-11991c"}
    assert {r.profile_rev for r in recs} == {""}
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", r.data_version) for r in recs)
    prof = tmp_path / "rev.yaml"
    prof.write_text((ROOT / "profiles" / "mil-std-11991c.yaml").read_text() + "\nrevision: B\n")
    assert main([str(FIXTURES / "mil_sample.csv"), "--profile", str(prof), "--out", str(tmp_path / "b")]) == 0
    recs = read_review_csv(tmp_path / "b" / "mil-std-11991c-requirements-review-initial.csv")
    assert {r.profile_rev for r in recs} == {"B"}
