"""Translate a customer's requirement CSV into code and write the review files.

  python manage.py translate SPEC.csv [--profile PROFILE.yaml] [--out DIR]

Runs entirely on this machine; it never opens a network connection.
"""
from __future__ import annotations

import csv
import datetime
from pathlib import Path

from django.core.management.base import BaseCommand

from translator.build_requirements import segment
from translator.coverage import coverage_summary, coverage_table, pattern_counts, write_coverage_csv
from translator.io_csv import read_rows, write_review_csv
from translator.knowledge import classify_all, heading_map, load_knowledge
from translator.paths import GENERIC_PROFILE, SHARED_PATTERNS
from translator.patterns import load_patterns
from translator.profile import load_profile
from translator.review import to_review_records
from translator.review_page import render_review_page
from translator.translate import PatternTranslator


class Command(BaseCommand):
    help = "Translate a customer's requirement CSV (row number, text) into code for review."

    def add_arguments(self, parser):
        parser.add_argument("spec", help="customer CSV: row number, text")
        parser.add_argument("--profile", help="specification profile (YAML); default: generic")
        parser.add_argument("--out", help="output folder; default: out/<spec name>/")

    def handle(self, *args, **options):
        spec_path = Path(options["spec"])
        rows = read_rows(spec_path)
        profile = load_profile(Path(options["profile"]) if options["profile"] else GENERIC_PROFILE)
        name = spec_path.stem if profile.name == "generic" else profile.name
        out = Path(options["out"]) if options["out"] else Path("out") / name
        out.mkdir(parents=True, exist_ok=True)

        seg = segment(rows, profile)
        reqs = seg.requirements
        kb = profile.knowledge(load_knowledge())
        classes = classify_all(reqs, kb, profile.document_kind, heading_map(seg.headings))
        translator = PatternTranslator(load_patterns(profile.patterns_path, SHARED_PATTERNS), kb=kb)
        translations = [translator.translate(r, c) for r, c in zip(reqs, classes)]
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

        self.stdout.write(coverage_summary(table, counts))
        strengths: dict[str, int] = {}
        for t in translations:
            strengths[t.strength] = strengths.get(t.strength, 0) + 1
        self.stdout.write("  Requirement strength: " + ", ".join(f"{k} {v}" for k, v in sorted(strengths.items()))
                          + f" (knowledge base version {kb.version})")
        if profile.mode == "numbered" and seg.mode_used == "sentence":
            self.stdout.write("No section numbers matched the profile, so each shall/must/will sentence "
                              "became a requirement.")
        self.stdout.write(f"{len(seg.unassigned)} rows not assigned to any requirement: check {unassigned_path.name}")
        self.stdout.write(f"Wrote {len(records)} requirements to {out}/")
