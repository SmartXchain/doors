from django.conf import settings
from django.test import TestCase

from reviews.models import Requirement
from reviews.services import import_spec

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class BulkApproveTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        reqs = list(Requirement.objects.filter(spec=self.spec).order_by("order"))
        self.info = reqs[:4]
        for i, r in enumerate(self.info):
            r.type, r.code = "Informational", ""
            r.status = "Draft" if i == 3 else "Reviewed"
            r.reviewed_by = "Q. Ann" if i == 0 else "R. Lee"
            r.save()
        self.mandatory = reqs[4]
        self.mandatory.status, self.mandatory.reviewed_by = "Reviewed", "R. Lee"
        self.mandatory.save()
        self.url = f"/specs/{self.spec.pk}/approve-informational/"

    def status(self, r):
        return Requirement.objects.get(pk=r.pk).status

    def test_page_lists_eligible_items(self):
        r = self.client.get(self.url)
        for item in self.info[:3]:
            self.assertContains(r, item.req_id)
        self.assertNotContains(r, f"<td>{self.info[3].req_id}</td>", html=False)
        self.assertContains(r, 'aria-current="page">Approve informational items')

    def test_bulk_approval_skips_same_person(self):
        r = self.client.post(self.url, {"approved_by": "q. ann "}, follow=True)
        self.assertEqual([self.status(x) for x in self.info], ["Reviewed", "Approved", "Approved", "Draft"])
        self.assertEqual(self.status(self.mandatory), "Reviewed")
        approved = Requirement.objects.get(pk=self.info[1].pk)
        self.assertEqual(approved.approved_by, "q. ann")
        self.assertIsNotNone(approved.approved_date)
        self.assertContains(r, "Approved 2 informational items")
        self.assertContains(r, self.info[0].req_id)   # listed as skipped
        self.assertEqual(r.redirect_chain[-1][0], f"/specs/{self.spec.pk}/")

    def test_name_required(self):
        r = self.client.post(self.url, {"approved_by": ""}, follow=True)
        self.assertContains(r, "Approved by is required")
        self.assertEqual(self.status(self.info[1]), "Reviewed")

    def test_spec_page_has_button(self):
        self.assertContains(self.client.get(f"/specs/{self.spec.pk}/"), self.url)
