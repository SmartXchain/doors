from django.conf import settings
from django.test import TestCase

from reqtool.documents import DocumentReport, TableNote
from reviews.models import Specification
from reviews.services import available_profiles, import_spec, read_upload, retranslate
from reviews.tests.doc_makers import make_docx
from reviews.tests.test_document_upload import sample_pdf
from reviews.tests.test_profile_models import add_revision

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
SAMPLE = FIXTURES / "mil_sample.csv"


def report(**kw) -> dict:
    base = dict(kind="pdf", pages=60, tables=[
        TableNote(label="TABLE I", where="page 3", page=3),
        TableNote(label="TABLE III", where="page 14", page=14, ok=False, reason="caption found but no table could be read"),
    ], no_text_pages=[31, 32, 33, 34, 52])
    base.update(kw)
    return DocumentReport(**base).model_dump()


class DocumentPageTests(TestCase):
    def setUp(self):
        available_profiles()
        self.pdf_bytes = sample_pdf()
        self.pdf = import_spec("PDF spec", self.pdf_bytes, "sample.pdf", "mil-std-11991c")
        self.csv = import_spec("CSV spec", SAMPLE.read_bytes(), "mil_sample.csv", "mil-std-11991c")

    def test_view_pdf_inline(self):
        r = self.client.get(f"/specs/{self.pdf.pk}/original/")
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r["Content-Disposition"].startswith("inline"))
        self.assertIn("sample.pdf", r["Content-Disposition"])
        self.assertEqual(r.content, self.pdf_bytes)

    def test_download_office_attachment(self):
        data = make_docx([("p", "3.1 The unit shall work.")])
        spec = import_spec("Word spec", data, "spec.docx", "generic")
        r = self.client.get(f"/specs/{spec.pk}/original/")
        self.assertEqual(r["Content-Type"],
                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertEqual(r.content, data)
        page = self.client.get("/specifications/")
        self.assertContains(page, "Download original")

    def test_csv_has_no_original(self):
        self.assertEqual(self.client.get(f"/specs/{self.csv.pk}/original/").status_code, 404)
        page = self.client.get("/specifications/").content.decode()
        self.assertIn('title="uploaded as CSV"', page)
        self.assertIn(f'href="/specs/{self.pdf.pk}/original/" target="_blank" rel="noopener"', page)
        self.assertIn("View PDF", page)

    def test_list_defers_blob(self):
        r = self.client.get("/specifications/")
        for item in r.context["items"]:
            self.assertIn("source_file", item["spec"].get_deferred_fields())

    def test_pages_do_not_load_the_file(self):
        req = self.pdf.requirements.first()
        self.assertIn("source_file", Specification.objects.get(pk=self.pdf.pk).get_deferred_fields())
        from reviews.models import Requirement
        self.assertIn("source_file", Requirement.objects.get(pk=req.pk).spec.get_deferred_fields())
        for url in (f"/specs/{self.pdf.pk}/", f"/specs/{self.pdf.pk}/req/{req.req_id}/"):
            r = self.client.get(url)
            self.assertIn("source_file", r.context["spec"].get_deferred_fields(), url)
        self.assertEqual(self.client.get(f"/specs/{self.pdf.pk}/original/").content, self.pdf_bytes)

    def test_source_csv_round_trip(self):
        r = self.client.get(f"/specs/{self.pdf.pk}/source.csv")
        self.assertTrue(r["Content-Disposition"].startswith("attachment"))
        self.assertIn("sample-source.csv", r["Content-Disposition"])
        rows = read_upload(r.content, "sample-source.csv")
        stored = [(s.number, s.text) for s in self.pdf.rows.order_by("number")]
        self.assertEqual([(x.number, x.text) for x in rows], stored)
        self.assertContains(self.client.get(f"/specs/{self.pdf.pk}/"), "Download source CSV")

    def test_tables_note(self):
        Specification.objects.filter(pk=self.pdf.pk).update(document_report=report())
        r = self.client.get(f"/specs/{self.pdf.pk}/")
        self.assertContains(r, "Tables found: 2. Could not be extracted: 1")
        self.assertContains(r, "TABLE III")
        self.assertContains(r, f'href="/specs/{self.pdf.pk}/original/#page=14"', html=False)
        self.assertContains(r, "Pages with no text (may be a table or figure):")
        self.assertContains(r, "31–34")
        self.assertContains(r, f'href="/specs/{self.pdf.pk}/original/#page=52"', html=False)

    def test_scrambled_tables_listed_apart(self):
        data = report(tables=[
            TableNote(label="TABLE I", where="page 3", page=3),
            TableNote(label="TABLE II", where="page 5", page=5, ok=False,
                      reason="text in the rows may be scrambled: 2 of 6 table rows are split or out of order"),
            TableNote(label="TABLE III", where="page 14", page=14, ok=False, reason="caption found but no table could be read"),
        ])
        Specification.objects.filter(pk=self.pdf.pk).update(document_report=data)
        r = self.client.get(f"/specs/{self.pdf.pk}/")
        self.assertContains(r, "Tables found: 3. Could not be extracted: 1")
        self.assertContains(r, "Text may be scrambled in the rows: 1")
        self.assertContains(r, "2 of 6 table rows are split or out of order")
        self.assertContains(r, f'href="/specs/{self.pdf.pk}/original/#page=5"', html=False)

    def test_figures_listed(self):
        data = report(kind="pptx", tables=[], no_text_pages=[], figures=["picture on slide 2", "chart on slide 4"])
        Specification.objects.filter(pk=self.pdf.pk).update(document_report=data, source_kind="pptx")
        r = self.client.get(f"/specs/{self.pdf.pk}/")
        self.assertContains(r, "Tables found: 0")
        self.assertContains(r, "Pictures and charts (may be a table or figure): picture on slide 2, chart on slide 4")

    def test_tables_note_escaped(self):
        bad = report(tables=[TableNote(label="<script>alert(1)</script>", where="page 2", page=2, ok=False,
                                       reason="x")])
        Specification.objects.filter(pk=self.pdf.pk).update(document_report=bad)
        r = self.client.get(f"/specs/{self.pdf.pk}/")
        self.assertNotContains(r, "<script>alert(1)</script>", html=False)
        self.assertContains(r, "&lt;script&gt;alert(1)&lt;/script&gt;", html=False)

    def test_note_absent_for_csv(self):
        r = self.client.get(f"/specs/{self.csv.pk}/")
        self.assertNotContains(r, "Tables found")
        self.assertNotContains(r, "Download source CSV")

    def test_retranslated_view_pdf(self):
        add_revision("mil-std-11991c", "A", "mode: numbered")
        new = retranslate(self.pdf, "PDF spec (Rev A)")
        r = self.client.get(f"/specs/{new.pk}/original/")
        self.assertEqual(r.content, self.pdf_bytes)
