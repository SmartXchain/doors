from django.conf import settings
from django.test import TestCase

from reviews.models import Requirement
from reviews.services import code_hash, import_spec, spec_summary

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class NotApplicableTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.req = Requirement.objects.filter(spec=self.spec, type="Needs manual translation").first()
        self.url = f"/specs/{self.spec.pk}/req/{self.req.req_id}/"

    def mark(self, name="R. Lee", **extra):
        data = {"reviewed_by": name, "code_hash": code_hash(self.req.code), **extra}
        return self.client.post(self.url + "not-applicable/", data, follow=True)

    def reload(self):
        return Requirement.objects.get(pk=self.req.pk)

    def test_button_shown(self):
        self.assertContains(self.client.get(self.url), "Not applicable")

    def test_mark_blanks_code(self):
        r = self.mark()
        req = self.reload()
        self.assertEqual((req.code, req.status, req.reviewed_by), ("", "Not applicable", "R. Lee"))
        self.assertIsNotNone(req.reviewed_date)
        self.assertContains(r, "marked not applicable")
        self.assertEqual(req.type, "Informational")
        self.assertEqual(r.redirect_chain[-1][0], f"/specs/{self.spec.pk}/")

    def test_name_required(self):
        r = self.mark(name=" ")
        self.assertContains(r, "Reviewed by is required")
        self.assertEqual(self.reload().status, "Draft")

    def test_stale_page_refused(self):
        r = self.mark(code_hash="stale")
        self.assertContains(r, "code changed since this page was loaded")
        self.assertEqual(self.reload().status, "Draft")

    def test_summary_excludes_not_applicable_from_manual(self):
        before = spec_summary(self.spec)["manual"]
        self.mark()
        s = spec_summary(self.spec)
        self.assertEqual(s["manual"], before - 1)
        self.assertEqual(s["not_applicable"], 1)

    def test_entering_code_returns_to_draft(self):
        self.mark()
        self.client.post(self.url + "code/", {"code": f'manual("{self.req.req_id}")'})
        req = self.reload()
        self.assertEqual(req.status, "Draft")
        self.assertTrue(req.code)
        self.assertEqual(req.type, "Needs manual translation")

    def test_export_passes_check_review(self):
        from reqtool.io_csv import read_review_csv
        from reqtool.review import check_review
        import tempfile, pathlib
        self.mark()
        data = self.client.get(f"/specs/{self.spec.pk}/review.csv").content
        p = pathlib.Path(tempfile.mkdtemp()) / "r.csv"
        p.write_bytes(data)
        self.assertEqual([m for m in check_review(read_review_csv(p)) if m.startswith(self.req.req_id + ":")], [])
