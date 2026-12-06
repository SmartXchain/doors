import csv
import io

from django.conf import settings
from django.test import TestCase

from reqtool.models import REVIEW_COLUMNS
from reviews.models import Specification
from reviews.services import import_spec, spec_summary

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


def load(name="Sample"):
    return import_spec(name, (FIXTURES / "mil_sample.csv").read_bytes(), "mil_sample.csv", "mil-std-11991c")


class LandingTests(TestCase):
    def test_empty_landing_prompts_upload(self):
        r = self.client.get("/specifications/")
        self.assertContains(r, "No specifications yet")
        self.assertContains(r, 'href="/upload/?type=spec"')
        self.assertContains(r, 'breadcrumb-item active" aria-current="page">Specifications')

    def test_landing_lists_spec(self):
        spec = load()
        r = self.client.get("/specifications/")
        self.assertContains(r, f'href="/specs/{spec.pk}/"')
        self.assertContains(r, "Upload file")
        self.assertNotContains(r, "Upload specification")
        self.assertContains(r, "<td>10</td>", html=True)


class SummaryTests(TestCase):
    def test_summary_numbers(self):
        spec = load()
        s = spec_summary(spec)
        self.assertEqual(s["rows"], 53)
        self.assertEqual(s["requirements"], 10)
        others = spec.requirements.filter(type__in=["Recommendation", "Informational"]).count()
        self.assertEqual(s["translated"] + s["manual"] + others, 10)
        self.assertEqual(s["status_counts"]["Draft"], 10)
        self.assertTrue(any("manual translation" in n for n in s["auto_notes"]) == (s["manual"] > 0))
        self.assertEqual(sum(a["total"] for a in s["by_area"]), 10)

    def test_table_note(self):
        spec = load()
        req = spec.requirements.first()
        req.source_text += "\n9999: see TABLE A-II for factors"
        req.save()
        s = spec_summary(spec)
        self.assertEqual(s["tables"], 1)
        self.assertTrue(any("TABLE" in n for n in s["auto_notes"]))


class SpecDetailTests(TestCase):
    def setUp(self):
        self.spec = load()
        self.url = f"/specs/{self.spec.pk}/"

    def test_page_shows_summary_and_breadcrumbs(self):
        r = self.client.get(self.url)
        self.assertContains(r, 'href="/">Home</a>', html=False)
        self.assertContains(r, 'aria-current="page">Sample')
        self.assertContains(r, "Requirements found")
        self.assertContains(r, "C.3.4.11")

    def test_filters(self):
        r = self.client.get(self.url, {"status": "Draft", "q": "zinc"})
        self.assertContains(r, "C.3.4.11")
        self.assertNotContains(r, "4.4.1 ")
        r = self.client.get(self.url, {"area": "Parts list"})
        self.assertContains(r, "C.2.3.3")
        self.assertNotContains(r, "C.3.4.11")

    def test_notes_saved(self):
        r = self.client.post(f"{self.url}notes/", {"notes": "Tables in Appendix A need values."})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.assertEqual(Specification.objects.get(pk=self.spec.pk).notes, "Tables in Appendix A need values.")
        self.assertContains(self.client.get(self.url), "Tables in Appendix A need values.")

    def test_unassigned_page(self):
        self.spec.rows.filter(number=7102).update(assigned=False)
        r = self.client.get(f"{self.url}unassigned/")
        self.assertContains(r, "7102")
        self.assertContains(r, 'aria-current="page">Unassigned rows')
        self.assertContains(r, f'href="/specs/{self.spec.pk}/">Sample</a>', html=False)

    def test_export_review_csv(self):
        r = self.client.get(f"{self.url}review.csv")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        text = r.content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0], REVIEW_COLUMNS)
        self.assertEqual(len(rows), 11)

    def test_export_tests_csv(self):
        r = self.client.get(f"{self.url}tests.csv")
        header = next(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        self.assertEqual(header, ["req_id", "expected", "actual", "inputs", "tested_by", "run_at", "current"])

    def test_odd_spec_name(self):
        spec = load("ACME Rev B/2")
        r = self.client.get(f"/specs/{spec.pk}/")
        self.assertContains(r, "ACME Rev B/2")
        self.assertEqual(self.client.get(f"/specs/{spec.pk}/review.csv").status_code, 200)
