from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from reqtool.knowledge import load_knowledge
from reviews.models import Requirement, Specification
from reviews.services import import_spec, spec_summary

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class DocumentTypeTests(TestCase):
    def post(self, **overrides):
        data = {"name": "Sample", "profile": "mil-std-11991c", "document_type": "Specification",
                "file": SimpleUploadedFile("s.csv", (FIXTURES / "mil_sample.csv").read_bytes(), "text/csv")}
        data.update(overrides)
        return self.client.post("/upload/", {k: v for k, v in data.items() if v is not None}, follow=True)

    def test_document_type_required(self):
        r = self.post(document_type=None)
        self.assertContains(r, "Choose the document type")
        self.assertFalse(Specification.objects.exists())

    def test_landing_groups_by_type(self):
        self.post(name="ACME TDP Rev A", document_type="Technical data package")
        self.post(name="Customer Spec", document_type="Specification")
        html = self.client.get("/").content.decode()
        tdp, spec = html.index('id="tdp"'), html.index('id="spec"')
        self.assertLess(tdp, spec)
        self.assertLess(tdp, html.index("ACME TDP Rev A"))
        self.assertLess(html.index("ACME TDP Rev A"), spec)
        self.assertGreater(html.index("Customer Spec"), spec)

    def test_breadcrumb_shows_type(self):
        self.post(name="ACME TDP Rev A", document_type="Technical data package")
        spec = Specification.objects.get()
        r = self.client.get(f"/specs/{spec.pk}/")
        self.assertContains(r, 'href="/#tdp">Technical data packages</a>', html=False)
        r = self.client.get(f"/specs/{spec.pk}/req/C.3.4.11/")
        self.assertContains(r, 'href="/#tdp">Technical data packages</a>', html=False)

    def test_imported_fields(self):
        spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c",
                           "Technical data package")
        kb = load_knowledge()
        self.assertEqual((spec.document_type, spec.kb_version, spec.kb_sha256),
                         ("Technical data package", kb.version, kb.sha256))
        zinc = Requirement.objects.get(spec=spec, req_id="C.3.4.11")
        self.assertEqual(zinc.strength, "Mandatory")
        self.assertEqual(zinc.applicability, "Applicable")
        s = spec_summary(spec)
        self.assertEqual(sum(s["by_strength"].values()), s["requirements"])
        self.assertEqual((s["kb_version"], s["kb_sha256"]), (kb.version, kb.sha256))
