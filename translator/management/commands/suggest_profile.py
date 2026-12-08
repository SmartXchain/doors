"""Print a draft profile for a customer's requirement CSV.

  python manage.py suggest_profile SPEC.csv > translator/data/profiles/customer-x.yaml
"""
from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand

from translator.io_csv import read_rows
from translator.suggest import suggest_profile


class Command(BaseCommand):
    help = "Print a draft profile (YAML) for a customer's requirement CSV, to edit and save."

    def add_arguments(self, parser):
        parser.add_argument("spec", help="customer CSV: row number, text")

    def handle(self, *args, **options):
        spec_path = Path(options["spec"])
        self.stdout.write(suggest_profile(read_rows(spec_path), spec_path.stem), ending="")
