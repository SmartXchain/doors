from django.conf import settings
from django.test import TestCase

from reviews.models import Requirement
from reviews.models import TestCase as Case
from reviews.services import code_hash, import_spec

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class TestPanelTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.zinc = Requirement.objects.get(spec=self.spec, req_id="C.3.4.11")
        self.url = f"/specs/{self.spec.pk}/req/C.3.4.11/"

    def run_test(self, zinc="25", approval=False, expected="fail", tester="T. Ng"):
        data = {"in_0": zinc, "expected": expected, "tested_by": tester,
                "code_hash": code_hash(Requirement.objects.get(pk=self.zinc.pk).code)}
        if approval:
            data["in_1"] = "on"
        return self.client.post(self.url + "tests/run/", data, follow=True)

    def test_panel_shows_inputs(self):
        r = self.client.get(self.url)
        self.assertContains(r, "material.pct[&#x27;zinc&#x27;]")
        self.assertContains(r, "government_approval")
        self.assertContains(r, 'type="checkbox"')
        self.assertContains(r, "Run test")

    def test_run_saves_matching_test(self):
        r = self.run_test("25", expected="fail")
        case = Case.objects.get(requirement=self.zinc)
        self.assertEqual((case.expected, case.actual), ("fail", "fail"))
        self.assertEqual(case.inputs, {"material.pct['zinc']": "25", "government_approval": False})
        self.assertEqual(case.tested_by, "T. Ng")
        self.assertContains(r, "matches expected")

    def test_mismatch_reported(self):
        r = self.run_test("10", expected="fail")
        self.assertContains(r, "does not match expected")
        self.assertEqual(Case.objects.get(requirement=self.zinc).actual, "pass")

    def test_not_a_number_not_saved(self):
        r = self.run_test("20%")
        self.assertContains(r, "must be a number")
        self.assertFalse(Case.objects.exists())

    def test_tester_required(self):
        r = self.run_test("25", tester="")
        self.assertContains(r, "Tested by is required")
        self.assertFalse(Case.objects.exists())

    def test_expected_required(self):
        r = self.client.post(self.url + "tests/run/", {"in_0": "25", "tested_by": "T",
                                                       "code_hash": code_hash(self.zinc.code)}, follow=True)
        self.assertContains(r, "Choose the expected result")
        self.assertFalse(Case.objects.exists())

    def test_review_after_pass_and_fail_then_stale(self):
        self.run_test("10", expected="pass")
        self.run_test("25", expected="fail")
        self.client.post(self.url + "signoff/", {"status": "Reviewed", "reviewed_by": "R", "area": self.zinc.area,
                                                 "categories": "all", "code_hash": code_hash(self.zinc.code)})
        self.assertEqual(Requirement.objects.get(pk=self.zinc.pk).status, "Reviewed")
        self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 30)'})
        r = self.client.get(self.url)
        self.assertContains(r, "stale")
        current = Requirement.objects.get(pk=self.zinc.pk).code
        r = self.client.post(self.url + "signoff/", {"status": "Reviewed", "reviewed_by": "R",
                                                     "area": self.zinc.area, "categories": "all",
                                                     "code_hash": code_hash(current)}, follow=True)
        self.assertContains(r, "Needs a current test")
        self.assertEqual(Requirement.objects.get(pk=self.zinc.pk).status, "Draft")

    def test_rerun_and_delete(self):
        self.run_test("25", expected="fail")
        old = Case.objects.get()
        self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 30)'})
        self.client.post(self.url + f"tests/{old.pk}/rerun/", {"tested_by": "T. Ng"})
        new = Case.objects.exclude(pk=old.pk).get()
        self.assertTrue(new.is_current)
        self.assertEqual(new.actual, "pass")
        self.client.post(self.url + f"tests/{old.pk}/delete/")
        self.assertEqual(list(Case.objects.values_list("pk", flat=True)), [new.pk])

    def test_rerun_needs_tester(self):
        self.run_test("25", expected="fail")
        old = Case.objects.get()
        r = self.client.post(self.url + f"tests/{old.pk}/rerun/", {"tested_by": ""}, follow=True)
        self.assertContains(r, "Tested by is required")
        self.assertEqual(Case.objects.count(), 1)

    def test_evidence_has_no_panel(self):
        r = self.client.get(f"/specs/{self.spec.pk}/req/4.4.1/")
        self.assertContains(r, "No runnable code")
        self.assertNotContains(r, "Run test")

    def test_spec_table_shows_test_evidence(self):
        self.run_test("10", expected="pass")
        self.run_test("25", expected="fail")
        r = self.client.get(f"/specs/{self.spec.pk}/")
        self.assertContains(r, "✓ pass")
        self.assertContains(r, "✓ fail")

    def test_stale_test_form_refused(self):
        old_hash = code_hash(self.zinc.code)
        self.client.post(self.url + "code/", {"code": 'rule("C.3.4.11",\n  fail_if = material.pct["zinc"] > 30)'})
        r = self.client.post(self.url + "tests/run/", {"in_0": "25", "expected": "fail", "tested_by": "T",
                                                       "code_hash": old_hash}, follow=True)
        self.assertContains(r, "code changed since this page was loaded")
        self.assertFalse(Case.objects.exists())

    def test_deleting_evidence_resets_signoff(self):
        self.run_test("10", expected="pass")
        self.run_test("25", expected="fail")
        self.client.post(self.url + "signoff/", {"status": "Approved", "reviewed_by": "R", "approved_by": "J",
                                                 "area": self.zinc.area, "categories": "all",
                                                 "code_hash": code_hash(self.zinc.code)})
        self.assertEqual(Requirement.objects.get(pk=self.zinc.pk).status, "Approved")
        fail_test = Case.objects.get(expected="fail")
        r = self.client.post(self.url + f"tests/{fail_test.pk}/delete/", follow=True)
        self.assertEqual(Requirement.objects.get(pk=self.zinc.pk).status, "Draft")
        self.assertContains(r, "set back to Draft")

    def test_evaluator_type_error_is_message_not_500(self):
        code = 'rule("C.3.4.11",\n  fail_if = material.name in 5)'
        Requirement.objects.filter(pk=self.zinc.pk).update(code=code)
        r = self.client.post(self.url + "tests/run/", {"in_0": "steel", "expected": "fail", "tested_by": "T",
                                                       "code_hash": code_hash(code)}, follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Test not saved")
