#!/usr/bin/env python3
"""Offline requirements translator.

  python run.py SPEC.csv [--profile PROFILE.yaml] [--out DIR]
  python run.py SPEC.csv --suggest-profile
  python run.py --check-review SAVED.csv [--against INITIAL.csv]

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
    p.add_argument("--against", metavar="INITIAL_CSV",
                   help="with --check-review: flag sign-offs whose source text differs from this fresh run")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    from reqtool.io_csv import read_review_csv, read_rows, write_review_csv
    from reqtool.review import check_review

    if args.check_review:
        current = read_review_csv(Path(args.against)) if args.against else None
        problems = check_review(read_review_csv(Path(args.check_review)), current=current)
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

    import csv

    from reqtool.build_requirements import segment
    from reqtool.coverage import coverage_summary, coverage_table, pattern_counts, write_coverage_csv
    from reqtool.patterns import load_patterns
    from reqtool.profile import load_profile
    from reqtool.review import to_review_records
    from reqtool.review_page import render_review_page
    from reqtool.knowledge import classify_all, heading_map, load_knowledge
    from reqtool.translate import PatternTranslator

    profile = load_profile(Path(args.profile) if args.profile else GENERIC_PROFILE)
    name = spec_path.stem if profile.name == "generic" else profile.name
    out = Path(args.out) if args.out else Path("out") / name
    out.mkdir(parents=True, exist_ok=True)

    seg = segment(rows, profile)
    reqs = seg.requirements
    kb = profile.knowledge(load_knowledge())
    classes = classify_all(reqs, kb, profile.document_kind, heading_map(seg.headings))
    translator = PatternTranslator(load_patterns(profile.patterns_path, SHARED_PATTERNS), kb=kb)
    translations = [translator.translate(r, c) for r, c in zip(reqs, classes)]
    import datetime
    records = to_review_records(reqs, translations, kb_version=kb.version, profile=profile.name,
                                profile_rev=profile.revision,
                                data_version=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))

    table, counts = coverage_table(reqs, translations), pattern_counts(translations)
    write_coverage_csv(out / f"{name}-coverage-report.csv", table, counts)
    write_review_csv(out / f"{name}-requirements-review-initial.csv", records)
    (out / f"{name}-requirements-review.html").write_text(render_review_page(records, name), encoding="utf-8")

    unassigned_path = out / f"{name}-unassigned-rows.csv"
    with open(unassigned_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Row", "Text"])
        w.writerows([r.number, r.text] for r in seg.unassigned)

    print(coverage_summary(table, counts))
    strengths: dict[str, int] = {}
    for t in translations:
        strengths[t.strength] = strengths.get(t.strength, 0) + 1
    print("  Requirement strength: " + ", ".join(f"{k} {v}" for k, v in sorted(strengths.items()))
          + f" (knowledge base version {kb.version})")
    if profile.mode == "numbered" and seg.mode_used == "sentence":
        print("No section numbers matched the profile, so each shall/must/will sentence became a requirement.")
    print(f"{len(seg.unassigned)} rows not assigned to any requirement: check {unassigned_path.name}")
    print(f"Wrote {len(records)} requirements to {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
