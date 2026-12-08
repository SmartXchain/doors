"""Check a saved review CSV: valid code, known fields, sign-off names.

  python manage.py check_review SAVED.csv [--against INITIAL.csv]

Exits with status 1 when problems are found.
"""
from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from translator.io_csv import read_review_csv
from translator.review import check_review


class Command(BaseCommand):
    help = "Check a saved review CSV before handing it over."

    def add_arguments(self, parser):
        parser.add_argument("saved", metavar="SAVED_CSV", help="the review CSV saved from the review page")
        parser.add_argument("--against", metavar="INITIAL_CSV",
                            help="flag sign-offs whose source text differs from this fresh run")

    def handle(self, *args, **options):
        current = read_review_csv(Path(options["against"])) if options["against"] else None
        problems = check_review(read_review_csv(Path(options["saved"])), current=current)
        for msg in problems:
            self.stdout.write(msg)
        if problems:
            raise CommandError(f"{len(problems)} problem(s) found")
        self.stdout.write("OK")
