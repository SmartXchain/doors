import datetime

from django.conf import settings
from django.test import TestCase
from django.utils.html import escape

from reviews.models import Requirement
from reviews.models import TestCase as Case
from reviews.services import code_hash, import_spec

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
ZINC_CODE_FRAGMENT = 'material.pct["zinc"] > 20'


class RequirementPageTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.zinc = Requirement.objects.get(spec=self.spec, req_id="C.3.4.11")
        self.url = f"/specs/{self.spec.pk}/req/C.3.4.11/"

    def signoff(self, **data):
        base = {"status": "Draft", "reviewed_by": "", "reviewed_date": "", "approved_by": "", "approved_date": "",
                "area": self.zinc.area, "categories": "all", "notes": "",
                "code_hash": code_hash(Requirement.objects.get(pk=self.zinc.pk).code)}
        base.update(data)
        return self.client.post(self.url + "signoff/", base, follow=True)

    def reload(self):
        return Requirement.objects.get(pk=self.zinc.pk)

    def add_tests(self, req):
        for exp in ("pass", "fail"):
            Case.objects.create(requirement=req, inputs={}, expected=exp, actual=exp, code_snapshot=req.code,
                                tested_by="t")

    def test_page_shows_source_code_and_breadcrumbs(self):
        r = self.client.get(self.url)
        self.assertContains(r, "7102")
        self.assertContains(r, "Zinc or zinc alloys")
        self.assertContains(r, escape(ZINC_CODE_FRAGMENT))
        self.assertContains(r, f'href="/specs/{self.spec.pk}/">Sample</a>', html=False)
        self.assertContains(r, 'aria-current="page">C.3.4.11 Zinc or Zinc Alloys')

    def test_odd_ids_resolve(self):
        for rid in ("C.2.5.5-b", "5.2.17.8.a"):
            Requirement.objects.create(spec=self.spec, order=99, req_id=rid, title="Odd", code=f'manual("{rid}")')
            self.assertEqual(self.client.get(f"/specs/{self.spec.pk}/req/{rid}/").status_code, 200)

    def test_invalid_code_refused(self):
        r = self.client.post(self.url + "code/", {"code": "rule("}, follow=True)
        self.assertContains(r, "not valid Python syntax")
        self.assertIn(ZINC_CODE_FRAGMENT, self.reload().code)

    def test_unknown_field_refused(self):
        r = self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11",\n  fail_if = part.colour == 1)'},
                             follow=True)
        self.assertContains(r, "part.colour")
        self.assertIn(ZINC_CODE_FRAGMENT, self.reload().code)

    def test_valid_code_saved(self):
        new = 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 25)'
        self.client.post(self.url + "code/", {"code": new})
        self.assertEqual(self.reload().code, new)

    def test_approved_without_name_refused(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Approved", reviewed_by="R")
        self.assertContains(r, "Approved by is required")
        self.assertEqual(self.reload().status, "Draft")

    def test_reviewed_rule_without_tests_refused(self):
        r = self.signoff(status="Reviewed", reviewed_by="R")
        self.assertContains(r, "Needs a current test expected to pass that passed")
        self.assertContains(r, "Needs a current test expected to fail that failed")
        self.assertEqual(self.reload().status, "Draft")

    def test_reviewed_with_tests_and_date_filled(self):
        self.add_tests(self.zinc)
        self.signoff(status="Reviewed", reviewed_by="R. Lee")
        req = self.reload()
        self.assertEqual(req.status, "Reviewed")
        self.assertEqual(req.reviewed_date, datetime.date.today())

    def test_evidence_reviewed_without_tests(self):
        ev = Requirement.objects.get(spec=self.spec, req_id="4.4.1")
        self.assertTrue(ev.code.startswith("evidence("))
        url = f"/specs/{self.spec.pk}/req/4.4.1/signoff/"
        self.client.post(url, {"status": "Reviewed", "reviewed_by": "R", "area": ev.area, "categories": "all",
                               "code_hash": code_hash(ev.code)})
        self.assertEqual(Requirement.objects.get(pk=ev.pk).status, "Reviewed")

    def test_rejected_needs_nothing(self):
        self.signoff(status="Rejected")
        self.assertEqual(self.reload().status, "Rejected")

    def test_code_change_resets_approved(self):
        self.add_tests(self.zinc)
        self.signoff(status="Approved", reviewed_by="R", approved_by="J")
        self.assertEqual(self.reload().status, "Approved")
        r = self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 30)'},
                             follow=True)
        self.assertEqual(self.reload().status, "Draft")
        self.assertContains(r, "status set back to Draft")

    def test_prev_next_links(self):
        r = self.client.get(self.url)
        reqs = list(self.spec.requirements.all())
        i = [x.req_id for x in reqs].index("C.3.4.11")
        self.assertContains(r, f'/specs/{self.spec.pk}/req/{reqs[i - 1].req_id}/')
        if i + 1 < len(reqs):
            self.assertContains(r, f'/specs/{self.spec.pk}/req/{reqs[i + 1].req_id}/')

    def test_stale_signoff_form_refused(self):
        self.add_tests(self.zinc)
        old_hash = code_hash(self.zinc.code)
        self.signoff(status="Approved", reviewed_by="R", approved_by="J")
        new = 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 30)'
        self.client.post(self.url + "code/", {"code": new})
        self.add_tests(self.reload())
        r = self.signoff(status="Approved", reviewed_by="R", approved_by="J", notes="typo fix", code_hash=old_hash)
        self.assertContains(r, "code changed since this page was loaded")
        self.assertEqual(self.reload().status, "Draft")

    def test_rule_without_fail_if_cannot_skip_tests(self):
        r = self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11", applies_to = ["material"])'},
                             follow=True)
        self.assertContains(r, "fail_if")
        self.assertIn(ZINC_CODE_FRAGMENT, self.reload().code)


class QualitySignoffTests(RequirementPageTests):
    def test_independent_approval(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Approved", reviewed_by="R. Lee", approved_by=" r. lee ")
        self.assertContains(r, "Approved by must be a different person from Reviewed by (independent approval)")
        self.assertEqual(self.reload().status, "Draft")

    def test_kc_needs_note_and_owner(self):
        self.add_tests(self.zinc)
        r = self.signoff(status="Reviewed", reviewed_by="R", key_characteristic="on")
        self.assertContains(r, "Key characteristic needs a KC note and a KC owner")
        self.signoff(status="Reviewed", reviewed_by="R", key_characteristic="on",
                     kc_note="Zinc content varies by lot", kc_owner="Materials engineering")
        req = self.reload()
        self.assertEqual((req.status, req.key_characteristic, req.kc_owner), ("Reviewed", True, "Materials engineering"))

    def test_recommendation_with_manual_code_not_approved(self):
        Requirement.objects.filter(pk=self.zinc.pk).update(type="Recommendation", code='manual("C.3.4.11")')
        r = self.signoff(status="Approved", reviewed_by="R", approved_by="Q")
        self.assertContains(r, "a Recommendation must be adopted")
        self.assertEqual(self.reload().status, "Draft")
