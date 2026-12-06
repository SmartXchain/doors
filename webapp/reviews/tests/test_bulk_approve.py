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
            r.type, r.code, r.flags = "Informational", "", ""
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
        ids = [x.req_id for x in self.info]
        r = self.client.post(self.url, {"approved_by": "q. ann ", "ids": ids}, follow=True)
        self.assertEqual([self.status(x) for x in self.info], ["Reviewed", "Approved", "Approved", "Draft"])
        self.assertEqual(self.status(self.mandatory), "Reviewed")
        approved = Requirement.objects.get(pk=self.info[1].pk)
        self.assertEqual(approved.approved_by, "q. ann")
        self.assertIsNotNone(approved.approved_date)
        self.assertContains(r, "Approved 2 informational items")
        self.assertContains(r, self.info[0].req_id)   # listed as skipped
        self.assertEqual(r.redirect_chain[-1][0], f"/specs/{self.spec.pk}/")

    def test_name_required(self):
        r = self.client.post(self.url, {"approved_by": "", "ids": [self.info[1].req_id]}, follow=True)
        self.assertContains(r, "Approved by is required")
        self.assertEqual(self.status(self.info[1]), "Reviewed")

    def test_spec_page_has_button(self):
        self.assertContains(self.client.get(f"/specs/{self.spec.pk}/"), self.url)


class BulkApproveScopeTests(BulkApproveTests):
    def test_not_applicable_and_flagged_items_excluded(self):
        na, flagged = self.info[1], self.info[2]
        Requirement.objects.filter(pk=na.pk).update(applicability="Not applicable", na_justification="Ground only")
        Requirement.objects.filter(pk=flagged.pk).update(flags="mandatory by pattern X: confirm")
        r = self.client.get(self.url)
        self.assertEqual([x.req_id for x in r.context["items"]], [self.info[0].req_id])
        self.client.post(self.url, {"approved_by": "Q. Ann", "ids": [na.req_id, flagged.req_id]})
        self.assertEqual([self.status(na), self.status(flagged)], ["Reviewed", "Reviewed"])

    def test_only_listed_items_approved(self):
        late = self.info[3]
        Requirement.objects.filter(pk=late.pk).update(status="Reviewed")   # reviewed after the page loaded
        self.client.post(self.url, {"approved_by": "Z. Q", "ids": [self.info[1].req_id]})
        self.assertEqual([self.status(self.info[1]), self.status(self.info[2]), self.status(late)],
                         ["Approved", "Reviewed", "Reviewed"])

    def test_page_posts_listed_ids(self):
        self.assertContains(self.client.get(self.url), f'name="ids" value="{self.info[1].req_id}"', html=False)
