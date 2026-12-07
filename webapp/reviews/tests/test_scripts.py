import ast

from django.conf import settings
from django.test import TestCase

JOURNAL = settings.REPO_ROOT / "webapp" / "reviews" / "nx_scripts" / "discovery_journal.py"


class ScriptsPageTests(TestCase):
    def test_navbar_has_scripts(self):
        r = self.client.get("/")
        self.assertContains(r, 'href="/scripts/"', html=False)

    def test_page_lists_discovery_journal(self):
        r = self.client.get("/scripts/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Discovery journal")
        self.assertContains(r, 'href="/scripts/discovery_journal.py"', html=False)
        self.assertContains(r, 'aria-current="page"', html=False)

    def test_download_is_the_journal(self):
        r = self.client.get("/scripts/discovery_journal.py")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertIn("discovery_journal.py", r["Content-Disposition"])
        self.assertEqual(b"".join(r.streaming_content) if r.streaming else r.content, JOURNAL.read_bytes())

    def test_journal_is_valid_python(self):
        ast.parse(JOURNAL.read_text(encoding="utf-8"))
