import csv
import io
import pathlib
import tempfile

from django.test import TestCase

from reviews.models import Person, Requirement
from reviews.tests import test_requirement as rq
from translator.io_csv import read_review_csv
from translator.records import REVIEW_COLUMNS
from translator.review import check_review


class PageHelpers(TestCase):
    """RequirementPageTests' setUp and helpers without re-running its tests."""
    setUp = rq.RequirementPageTests.setUp
    signoff = rq.RequirementPageTests.signoff
    reload = rq.RequirementPageTests.reload
    add_tests = rq.RequirementPageTests.add_tests


class VersionStampTests(PageHelpers):
    def test_translation_version_shown(self):
        tv = self.spec.translation_version
        self.assertIn("Rev –", tv)
        for url in (f"/specs/{self.spec.pk}/", self.url, f"/specs/{self.spec.pk}/approve-informational/"):
            self.assertContains(self.client.get(url), tv)

    def test_export_version_columns(self):
        data = self.client.get(f"/specs/{self.spec.pk}/review.csv").content
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        self.assertEqual(list(rows[0].keys()), REVIEW_COLUMNS)
        self.assertEqual({(r["profile"], r["profile_rev"], r["data_version"]) for r in rows},
                         {("mil-std-11991c", "-", self.spec.data_version)})
        p = pathlib.Path(tempfile.mkdtemp()) / "r.csv"
        p.write_bytes(data)
        self.assertEqual(check_review(read_review_csv(p)), [])


class PeopleSignoffTests(PageHelpers):
    def setUp(self):
        super().setUp()
        Person.objects.create(name="R. Lee", role="Engineer")
        Person.objects.create(name="Q. Ann", role="Quality")
        Person.objects.create(name="Old Timer", role="Both", active=False)

    def test_reviewer_must_be_engineer(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Reviewed", reviewed_by="Q. Ann")
        self.assertContains(r, "Q. Ann is not an Engineer")
        self.assertEqual(self.reload().status, "Draft")

    def test_approver_must_be_quality(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Approved", reviewed_by="R. Lee", approved_by="R. Lee ")
        self.assertContains(r, "is not Quality")
        r = self.signoff(status="Approved", reviewed_by="R. Lee", approved_by="Nobody")
        self.assertContains(r, "Nobody is not in the people list — add them in Admin")
        self.assertEqual(self.reload().status, "Draft")

    def test_listed_people_sign(self):
        self.add_tests(self.zinc)
        self.signoff(status="Approved", reviewed_by="r. lee", approved_by="Q. Ann")
        req = self.reload()
        self.assertEqual((req.status, req.reviewed_by, req.approved_by), ("Approved", "R. Lee", "Q. Ann"))

    def test_inactive_person_refused(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Reviewed", reviewed_by="Old Timer")
        self.assertContains(r, "not in the people list")

    def test_not_applicable_needs_engineer(self):
        from reviews.services import code_hash
        req = Requirement.objects.filter(spec=self.spec, type="Needs manual translation").first()
        r = self.client.post(f"/specs/{self.spec.pk}/req/{req.req_id}/not-applicable/",
                             {"reviewed_by": "Q. Ann", "justification": "x", "code_hash": code_hash(req.code)},
                             follow=True)
        self.assertContains(r, "Q. Ann is not an Engineer")
        self.assertEqual(Requirement.objects.get(pk=req.pk).applicability, "Applicable")

    def test_bulk_needs_quality(self):
        info = Requirement.objects.filter(spec=self.spec).order_by("order")[:2]
        for i in info:
            Requirement.objects.filter(pk=i.pk).update(type="Informational", code="", flags="", status="Reviewed",
                                                       reviewed_by="R. Lee")
        url = f"/specs/{self.spec.pk}/approve-informational/"
        r = self.client.post(url, {"approved_by": "R. Lee", "ids": [i.req_id for i in info]}, follow=True)
        self.assertContains(r, "R. Lee is not Quality")
        self.assertEqual(Requirement.objects.filter(spec=self.spec, status="Approved").count(), 0)

    def test_datalist(self):
        r = self.client.get(self.url)
        self.assertContains(r, '<datalist id="people-engineer">', html=False)
        self.assertContains(r, '<option value="R. Lee">', html=False)
        self.assertContains(r, '<option value="Q. Ann">', html=False)
        self.assertNotContains(r, "Old Timer")
