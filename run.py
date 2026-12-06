#!/usr/bin/env python3
"""Offline requirements translator.

  python run.py SPEC.csv [--profile PROFILE.yaml] [--out DIR]
  python run.py SPEC.csv --suggest-profile
  python run.py --check-review SAVED.csv

Runs entirely on this machine; it never opens a network connection.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED_PATTERNS = HERE / "patterns" / "shared.yaml"
GENERIC_PROFILE = HERE / "profiles" / "generic.yaml"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Translate a customer's requirement CSV into code for review.")
    p.add_argument("spec", nargs="?", help="customer CSV: row number, text")
    p.add_argument("--profile", help="specification profile (YAML); default: generic")
    p.add_argument("--out", help="output folder; default: out/<spec name>/")
    p.add_argument("--suggest-profile", action="store_true", help="print a draft profile for SPEC and stop")
    p.add_argument("--check-review", metavar="SAVED_CSV", help="check a saved review CSV and stop")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    from reqtool.io_csv import read_review_csv, read_rows, write_review_csv
    from reqtool.review import check_review

    if args.check_review:
        problems = check_review(read_review_csv(Path(args.check_review)))
        for msg in problems:
            print(msg)
        print(f"{len(problems)} problem(s) found" if problems else "OK")
        return 1 if problems else 0

    if not args.spec:
        _parser().error("SPEC.csv is required")
    spec_path = Path(args.spec)
    rows = read_rows(spec_path)

    if args.suggest_profile:
        from reqtool.suggest import suggest_profile
        print(suggest_profile(rows, spec_path.stem), end="")
        return 0

    from reqtool.build_requirements import build_requirements
    from reqtool.coverage import coverage_summary, coverage_table, pattern_counts, write_coverage_csv
    from reqtool.patterns import load_patterns
    from reqtool.profile import load_profile
    from reqtool.review import to_review_records
    from reqtool.review_page import render_review_page
    from reqtool.translate import PatternTranslator

    profile = load_profile(Path(args.profile) if args.profile else GENERIC_PROFILE)
    name = spec_path.stem if profile.name == "generic" else profile.name
    out = Path(args.out) if args.out else Path("out") / name
    out.mkdir(parents=True, exist_ok=True)

    reqs = build_requirements(rows, profile)
    translator = PatternTranslator(load_patterns(profile.patterns_path, SHARED_PATTERNS))
    translations = [translator.translate(r) for r in reqs]
    records = to_review_records(reqs, translations)

    table, counts = coverage_table(reqs, translations), pattern_counts(translations)
    write_coverage_csv(out / f"{name}-coverage-report.csv", table, counts)
    write_review_csv(out / f"{name}-requirements-review-initial.csv", records)
    (out / f"{name}-requirements-review.html").write_text(render_review_page(records, name), encoding="utf-8")

    print(coverage_summary(table, counts))
    print(f"Wrote {len(records)} requirements to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
