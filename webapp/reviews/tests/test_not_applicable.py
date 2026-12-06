from django.conf import settings
from django.test import TestCase

from reqtool.io_csv import read_review_csv
from reqtool.review import check_review
from reviews.models import Requirement
from reviews.services import code_hash, import_spec, spec_summary

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
WHY = "Applies to space hardware only; this program is ground equipment."


class NotApplicableTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.req = Requirement.objects.filter(spec=self.spec, type="Needs manual translation").first()
        self.url = f"/specs/{self.spec.pk}/req/{self.req.req_id}/"

    def mark(self, name="R. Lee", justification=WHY, **extra):
        data = {"reviewed_by": name, "justification": justification, "code_hash": code_hash(self.req.code), **extra}
        return self.client.post(self.url + "not-applicable/", data, follow=True)

    def reload(self):
        return Requirement.objects.get(pk=self.req.pk)

    def signoff(self, **data):
        req = self.reload()
        base = {"status": req.status, "reviewed_by": req.reviewed_by, "approved_by": "", "area": req.area,
                "categories": "all", "notes": "", "code_hash": code_hash(req.code)}
        base.update(data)
        return self.client.post(self.url + "signoff/", base, follow=True)

    def test_button_shown_with_justification_box(self):
        r = self.client.get(self.url)
        self.assertContains(r, "Not applicable")
        self.assertContains(r, 'name="justification"')

    def test_mark_with_justification(self):
        r = self.mark()
        req = self.reload()
        self.assertEqual((req.code, req.applicability, req.status, req.type, req.reviewed_by, req.na_justification),
                         ("", "Not applicable", "Reviewed", "Informational", "R. Lee", WHY))
        self.assertIsNotNone(req.reviewed_date)
        self.assertEqual(r.redirect_chain[-1][0], f"/specs/{self.spec.pk}/")
        self.assertContains(self.client.get(self.url), WHY)

    def test_justification_required(self):
        r = self.mark(justification="  ")
        self.assertContains(r, "a justification is required to mark a requirement not applicable")
        self.assertEqual(self.reload().applicability, "Applicable")

    def test_name_required(self):
        r = self.mark(name=" ")
        self.assertContains(r, "Reviewed by is required")
        self.assertEqual(self.reload().applicability, "Applicable")

    def test_stale_page_refused(self):
        r = self.mark(code_hash="stale")
        self.assertContains(r, "code changed since this page was loaded")
        self.assertEqual(self.reload().applicability, "Applicable")

    def test_quality_approves_not_applicable(self):
        self.mark()
        self.signoff(status="Approved", approved_by="Q. Ann")
        req = self.reload()
        self.assertEqual((req.status, req.approved_by, req.applicability), ("Approved", "Q. Ann", "Not applicable"))

    def test_summary_counts(self):
        before = spec_summary(self.spec)["manual"]
        self.mark()
        s = spec_summary(self.spec)
        self.assertEqual(s["manual"], before - 1)
        self.assertEqual(s["na_count"], 1)

    def test_entering_code_returns_to_applicable_draft(self):
        self.mark()
        self.client.post(self.url + "code/", {"code": f'manual("{self.req.req_id}")'})
        req = self.reload()
        self.assertEqual((req.applicability, req.status, req.type), ("Applicable", "Draft", "Needs manual translation"))

    def test_export_passes_check_review(self):
        import pathlib
        import tempfile
        self.mark()
        p = pathlib.Path(tempfile.mkdtemp()) / "r.csv"
        p.write_bytes(self.client.get(f"/specs/{self.spec.pk}/review.csv").content)
        mine = [m for m in check_review(read_review_csv(p)) if m.startswith(self.req.req_id + ":")]
        self.assertEqual(mine, [])
