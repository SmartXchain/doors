import csv

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from reviews.models import Specification
from reviews.services import available_profiles, import_spec, retranslate
from reviews.tests.doc_makers import encrypted_pdf, make_docx, make_pdf, make_pptx, text_ops
from reviews.tests.test_profile_models import add_revision

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
SAMPLE = FIXTURES / "mil_sample.csv"


def sample_lines() -> list[str]:
    with open(SAMPLE, encoding="utf-8-sig", newline="") as f:
        return [row[1] for row in csv.reader(f)][1:]


def sample_pdf() -> bytes:
    lines = sample_lines()
    return make_pdf([text_ops(lines[i:i + 40]) for i in range(0, len(lines), 40)])


def upload(name: str, data: bytes):
    return SimpleUploadedFile(name, data)


class DocumentUploadTests(TestCase):
    def setUp(self):
        available_profiles()

    def post(self, file, name="Doc"):
        return self.client.post("/upload/", {"name": name, "profile": "mil-std-11991c",
                                             "document_type": "Specification", "file": file})

    def ids(self, spec):
        return list(spec.requirements.order_by("order").values_list("req_id", flat=True))

    def test_upload_pdf_translates(self):
        data = sample_pdf()
        r = self.post(upload("mil_sample.pdf", data))
        spec = Specification.objects.get(name="Doc")
        self.assertRedirects(r, f"/specs/{spec.pk}/", fetch_redirect_response=False)
        from_csv = import_spec("CSV", SAMPLE.read_bytes(), "mil_sample.csv", "mil-std-11991c")
        self.assertEqual(self.ids(spec), self.ids(from_csv))
        self.assertEqual(len(self.ids(spec)), 10)
        self.assertEqual((spec.source_kind, bytes(spec.source_file)), ("pdf", data))
        self.assertEqual(spec.report.kind, "pdf")
        self.assertEqual(spec.profile_revision, from_csv.profile_revision)
        self.assertEqual(spec.definitions, from_csv.definitions)

    def test_upload_docx(self):
        data = make_docx([("p", line) for line in sample_lines()])
        self.post(upload("spec.docx", data))
        spec = Specification.objects.get(name="Doc")
        self.assertEqual(spec.source_kind, "docx")
        self.assertEqual(len(self.ids(spec)), 10)

    def test_upload_pptx(self):
        data = make_pptx([[("text", "\n".join(sample_lines()))]])
        self.post(upload("spec.pptx", data))
        spec = Specification.objects.get(name="Doc")
        self.assertEqual(spec.source_kind, "pptx")
        self.assertEqual(len(self.ids(spec)), 10)

    def test_upload_extensions(self):
        self.post(upload("SPEC.PDF", sample_pdf()), name="Upper")
        self.assertTrue(Specification.objects.filter(name="Upper").exists())
        for name, message in (("a.doc", "Old Word/PowerPoint format: save it as .docx/.pptx first"),
                              ("b.ppt", "Old Word/PowerPoint format: save it as .docx/.pptx first"),
                              ("c.txt", "The file must be a .csv, .pdf, .docx or .pptx file")):
            r = self.post(upload(name, b"x"), name=name)
            self.assertContains(r, message)
            self.assertFalse(Specification.objects.filter(name=name).exists())

    def test_upload_unreadable_pdf_no_500(self):
        for data in (b"plain text, not a pdf", encrypted_pdf("Secret requirement text here", "pw")):
            r = self.post(upload("x.pdf", data))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "This file could not be read as PDF:")
        self.assertEqual(Specification.objects.count(), 0)

    def test_upload_all_blank_refused(self):
        r = self.post(upload("scan.pdf", make_pdf([b"", b""])))
        self.assertContains(r, "This file has no text layer (scanned?); it needs OCR first")
        self.assertEqual(Specification.objects.count(), 0)

    def test_retranslate_keeps_original(self):
        data = sample_pdf()
        self.post(upload("mil_sample.pdf", data))
        spec = Specification.objects.get(name="Doc")
        add_revision("mil-std-11991c", "A", "mode: numbered")
        new = retranslate(spec, "Doc (Rev A)")
        self.assertEqual((new.source_kind, bytes(new.source_file), new.document_report),
                         ("pdf", data, spec.document_report))

    def test_csv_upload_unchanged(self):
        spec = import_spec("CSV", SAMPLE.read_bytes(), "mil_sample.csv", "mil-std-11991c")
        self.assertEqual((spec.source_kind, spec.source_file, spec.document_report, spec.report),
                         ("csv", None, {}, None))

    def test_upload_form_accepts_documents(self):
        r = self.client.get("/upload/")
        self.assertContains(r, 'accept=".csv,.pdf,.docx,.pptx"', html=False)
        self.assertContains(r, "File (CSV, PDF, Word or PowerPoint)")
