from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from reviews.models import Requirement, SourceRow, Specification

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


def csv_file(content: bytes, name="spec.csv"):
    return SimpleUploadedFile(name, content, content_type="text/csv")


class UploadTests(TestCase):
    def post(self, **overrides):
        data = {"name": "Sample", "profile": "mil-std-11991c", "document_type": "Specification",
                "file": csv_file((FIXTURES / "mil_sample.csv").read_bytes(), "mil_sample.csv")}
        data.update(overrides)
        data = {k: v for k, v in data.items() if v is not None}
        return self.client.post("/upload/", data)

    def test_upload_page_has_breadcrumbs_and_profiles(self):
        r = self.client.get("/upload/")
        self.assertContains(r, 'href="/">Home</a>', html=False)
        self.assertContains(r, 'breadcrumb-item active" aria-current="page">Upload')
        self.assertContains(r, "mil-std-11991c")
        self.assertContains(r, "generic")

    def test_successful_upload(self):
        r = self.post()
        spec = Specification.objects.get(name="Sample")
        self.assertRedirects(r, f"/specs/{spec.pk}/", fetch_redirect_response=False)
        self.assertEqual(Requirement.objects.filter(spec=spec).count(), 10)
        self.assertEqual(SourceRow.objects.filter(spec=spec).count(), 53)
        zinc = Requirement.objects.get(spec=spec, req_id="C.3.4.11")
        self.assertIn('material.pct["zinc"] > 20', zinc.code)
        self.assertTrue(SourceRow.objects.get(spec=spec, number=7102).assigned)

    def test_not_csv_extension(self):
        r = self.post(file=csv_file(b"1,a\n", "spec.txt"))
        self.assertContains(r, "The file must be a .csv, .pdf, .docx or .pptx file")
        self.assertEqual(Specification.objects.count(), 0)

    def test_no_file(self):
        r = self.post(file=None)
        self.assertContains(r, "Choose a file to upload")
        self.assertEqual(Specification.objects.count(), 0)

    def test_bad_row_number(self):
        r = self.post(file=csv_file(b"Row,Text\n1,ok\nabc,text\n"))
        self.assertContains(r, "Line 3")
        self.assertEqual(Specification.objects.count(), 0)

    def test_one_column(self):
        r = self.post(file=csv_file(b"Row,Text\n1,ok\n2\n"))
        self.assertContains(r, "Line 3: expected two columns")

    def test_no_text_rows(self):
        r = self.post(file=csv_file(b"Row,Text\n1,\n2,  \n"))
        self.assertContains(r, "no rows with text")
        self.assertEqual(Specification.objects.count(), 0)

    def test_binary_file(self):
        r = self.post(file=csv_file(b"\x00\x01\x02\xff" * 10))
        self.assertContains(r, "not a text CSV")
        self.assertEqual(Specification.objects.count(), 0)

    def test_duplicate_name(self):
        self.post()
        r = self.post(file=csv_file((FIXTURES / "mil_sample.csv").read_bytes(), "again.csv"))
        self.assertContains(r, "already exists")
        self.assertEqual(Specification.objects.count(), 1)

    def test_unknown_profile(self):
        r = self.post(profile="nope")
        self.assertEqual(Specification.objects.count(), 0)
        self.assertEqual(r.status_code, 200)

    def test_cp1252_upload(self):
        r = self.post(name="Win", profile="generic", file=csv_file(b"1,3.1 Paint. Caf\xe9 parts shall be red.\n"))
        spec = Specification.objects.get(name="Win")
        self.assertIn("Café", Requirement.objects.get(spec=spec).source_text)


class UploadLabelTests(TestCase):
    def test_name_label_is_requirement_name(self):
        r = self.client.get("/upload/")
        self.assertContains(r, "Requirement name")
        self.assertNotContains(r, "Specification name")
