from django.db import IntegrityError
from django.test import TestCase

from reviews.models import Requirement, Specification
from reviews.models import TestCase as Case


CODE = 'rule("X.1",\n  fail_if = material.pct["zinc"] > 20)'


def make_req(code=CODE, spec_name="S1", req_id="X.1"):
    spec = Specification.objects.create(name=spec_name, profile="generic", file_name="s.csv")
    return Requirement.objects.create(spec=spec, order=0, req_id=req_id, title="T", code=code)


class ModelTests(TestCase):
    def test_test_evidence(self):
        req = make_req()
        Case.objects.create(requirement=req, inputs={}, expected="pass", actual="pass", code_snapshot=CODE,
                            tested_by="a")
        Case.objects.create(requirement=req, inputs={}, expected="fail", actual="fail", code_snapshot=CODE,
                            tested_by="a")
        self.assertEqual(req.test_evidence(), (True, True))

    def test_mismatch_does_not_count(self):
        req = make_req()
        Case.objects.create(requirement=req, inputs={}, expected="fail", actual="pass", code_snapshot=CODE,
                            tested_by="a")
        self.assertEqual(req.test_evidence(), (False, False))

    def test_code_change_makes_tests_stale(self):
        req = make_req()
        t = Case.objects.create(requirement=req, inputs={}, expected="pass", actual="pass", code_snapshot=CODE,
                                tested_by="a")
        req.code = CODE.replace("20", "25")
        req.save()
        self.assertEqual(list(req.tests_current()), [])
        self.assertFalse(Case.objects.get(pk=t.pk).is_current)
        self.assertEqual(req.test_evidence(), (False, False))

    def test_unique_req_id_per_spec(self):
        req = make_req()
        with self.assertRaises(IntegrityError):
            Requirement.objects.create(spec=req.spec, order=1, req_id="X.1", title="T2", code="")
