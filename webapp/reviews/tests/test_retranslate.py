from django.conf import settings
from django.forms.models import model_to_dict
from django.test import TestCase

from reviews.models import Requirement, Specification, TestCase as ReqTest
from reviews.services import available_profiles, default_retranslate_name, import_spec, removed_requirements, retranslate
from reviews.tests.test_profile_models import add_revision

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
KEEP = ("code", "type", "status", "reviewed_by", "reviewed_date", "approved_by", "approved_date", "applicability",
        "na_justification", "key_characteristic", "kc_note", "kc_owner", "deliverable", "notes", "categories")


class RetranslateTests(TestCase):
    def setUp(self):
        available_profiles()
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.url = f"/specs/{self.spec.pk}/retranslate/"
        q = Requirement.objects.filter(spec=self.spec)
        q.filter(req_id="C.3.4.11").update(status="Approved", reviewed_by="R. Lee", approved_by="Q. Ann",
                                           key_characteristic=True, kc_note="Zinc varies", kc_owner="Materials",
                                           notes="checked")
        q.filter(req_id="4.4.3").update(applicability="Not applicable", na_justification="Ground only",
                                        status="Reviewed", reviewed_by="R. Lee", type="Informational", code="")
        q.filter(req_id="C.2.3.3").update(status="Reviewed", reviewed_by="R. Lee")
        zinc = q.get(req_id="C.3.4.11")
        ReqTest.objects.create(requirement=zinc, inputs={"material": {"pct": {"zinc": 30}}}, expected="fail",
                               actual="fail", code_snapshot=zinc.code, tested_by="R. Lee")

    def req(self, spec, rid):
        return Requirement.objects.get(spec=spec, req_id=rid)

    def snapshot(self, spec):
        return ([model_to_dict(r) for r in Requirement.objects.filter(spec=spec).order_by("pk")],
                [model_to_dict(t) for t in ReqTest.objects.filter(requirement__spec=spec).order_by("pk")])

    def test_button_only_when_newer_revision(self):
        page = f"/specs/{self.spec.pk}/"
        self.assertNotContains(self.client.get(page), "Re-translate with")
        add_revision("mil-std-11991c", "A", "area_rules:\n  - {prefix: 'C.2', area: 'Design requirements'}")
        self.assertContains(self.client.get(page), "Re-translate with Rev A")

    def test_carry_over_unchanged(self):
        add_revision("mil-std-11991c", "A", "area_rules:\n  - {prefix: 'C.2', area: 'Design requirements'}")
        new = retranslate(self.spec, "Sample (Rev A)")
        self.assertEqual(new.profile_revision.rev, "A")
        for rid in ("C.3.4.11", "4.4.3", "C.2.3.3"):
            old, cur = self.req(self.spec, rid), self.req(new, rid)
            self.assertEqual({k: getattr(cur, k) for k in KEEP}, {k: getattr(old, k) for k in KEEP}, rid)
            self.assertEqual(cur.carry_note, "")
        self.assertEqual(self.req(new, "C.2.3.3").area, "Design requirements")   # area from the new revision
        zinc = self.req(new, "C.3.4.11")
        self.assertEqual(zinc.tests.count(), 1)
        self.assertEqual(zinc.tests.get().code_snapshot, zinc.code)
        self.assertEqual(zinc.test_evidence(), self.req(self.spec, "C.3.4.11").test_evidence())

    def test_changed_goes_to_draft(self):
        add_revision("mil-std-11991c", "A", "document_kind: handbook")
        new = retranslate(self.spec, "Sample (Rev A)")
        zinc = self.req(new, "C.3.4.11")
        self.assertEqual((zinc.status, zinc.carry_note, zinc.reviewed_by, zinc.key_characteristic),
                         ("Draft", "translation changed", "", False))
        self.assertEqual(zinc.tests.count(), 0)
        self.assertEqual(self.req(new, "C.3.4.10").carry_note, "")     # descriptive text: same translation

    def test_new_requirement(self):
        add_revision("mil-std-11991c", "A", "exclude_prefixes: ['C.3']")
        mid = retranslate(self.spec, "Sample (Rev A)")
        add_revision("mil-std-11991c", "B", "exclude_prefixes: []")
        new = retranslate(mid, "Sample (Rev B)")
        self.assertEqual(self.req(new, "C.3.4.11").carry_note, "new requirement")
        self.assertEqual(self.req(new, "C.2.3.3").status, "Reviewed")

    def test_old_spec_untouched(self):
        before = self.snapshot(self.spec)
        add_revision("mil-std-11991c", "A", "document_kind: handbook")
        retranslate(self.spec, "Sample (Rev A)")
        self.assertEqual(self.snapshot(self.spec), before)

    def test_removed_listed(self):
        add_revision("mil-std-11991c", "A", "exclude_prefixes: ['C.3']")
        new = retranslate(self.spec, "Sample (Rev A)")
        self.assertEqual(removed_requirements(new), ["C.3.4.1", "C.3.4.10", "C.3.4.11"])
        self.assertContains(self.client.get(f"/specs/{new.pk}/"), "C.3.4.11")

    def test_confirm_page_and_post(self):
        add_revision("mil-std-11991c", "A", "mode: numbered")
        r = self.client.get(self.url)
        self.assertContains(r, 'value="Sample (Rev A)"', html=False)
        r = self.client.post(self.url, {"name": "Sample (Rev A)"}, follow=True)
        new = Specification.objects.get(name="Sample (Rev A)")
        self.assertEqual(r.redirect_chain[-1][0], f"/specs/{new.pk}/")
        self.assertContains(r, "carried over")

    def test_name_collision(self):
        add_revision("mil-std-11991c", "A", "mode: numbered")
        retranslate(self.spec, default_retranslate_name(self.spec))
        self.assertEqual(default_retranslate_name(self.spec), "Sample (Rev A) 2")
        r = self.client.post(self.url, {"name": "Sample (Rev A)"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "already exists")
        self.assertEqual(Specification.objects.filter(name="Sample (Rev A)").count(), 1)

    def test_links(self):
        add_revision("mil-std-11991c", "A", "mode: numbered")
        new = retranslate(self.spec, "Sample (Rev A)")
        self.assertEqual(new.retranslated_from, self.spec)
        self.assertContains(self.client.get(f"/specs/{new.pk}/"), "Re-translated from")
        self.assertContains(self.client.get(f"/specs/{self.spec.pk}/"), "Superseded by")

    def test_requirement_page_shows_carry_note(self):
        add_revision("mil-std-11991c", "A", "document_kind: handbook")
        new = retranslate(self.spec, "Sample (Rev A)")
        r = self.client.get(f"/specs/{new.pk}/req/C.3.4.11/")
        self.assertContains(r, "translation changed")
        self.assertContains(r, f'href="/specs/{self.spec.pk}/req/C.3.4.11/"', html=False)
