"""Shared paths and helpers for the translator tests (the reviews tests use them too)."""
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from translator.paths import DATA_DIR

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXAMPLE_CSV = DATA_DIR / "examples" / "mil-std-11991.csv"


class TempDirTestCase(SimpleTestCase):
    """A test case with a fresh empty folder in self.tmp_path, removed afterwards."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = Path(tmp.name)
