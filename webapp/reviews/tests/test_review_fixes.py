import datetime

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from reviews.models import Profile, Requirement, TestCase as ReqTest
from reviews.services import available_profiles, import_spec, retranslate
from reviews.tests.test_profile_models import add_revision

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class EditFormData:
    def form_data(self, url, **changes):
        form = self.client.get(url).context["form"]
        data = {k: ("" if v is None else v) for k, v in form.initial.items()}
        data.update({"changed_by": "R. Lee", "reason": "test", "action": "save"})
        data.update(changes)
        return data


class PatternsFileTests(EditFormData, TestCase):
    def setUp(self):
        available_profiles()

    def test_unknown_patterns_file_refused(self):
        for value in ("../patterns/does-not-exist.yaml", "/etc/hostname", "../../etc/hostname"):
            r = self.client.post("/profiles/generic/edit/",
                                 self.form_data("/profiles/generic/edit/", patterns_file=value))
            self.assertEqual(r.status_code, 200, value)
            self.assertTrue(r.context["form"].errors.get("patterns_file"), value)
        self.assertEqual([x.rev for x in Profile.objects.get(name="generic").revisions.all()], ["-"])

    def test_broken_stored_patterns_file_is_upload_error(self):
        add_revision("generic", "A", "patterns_file: ../patterns/does-not-exist.yaml")
        from reviews.services import UploadError
        with self.assertRaises(UploadError):
            import_spec("S", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "generic")


class ReservedNameTests(EditFormData, TestCase):
    def test_new_is_reserved(self):
        available_profiles()
        r = self.client.post("/profiles/new/", self.form_data("/profiles/new/", name="new"))
        self.assertTrue(r.context["form"].errors.get("name"))
        self.assertFalse(Profile.objects.filter(name="new").exists())


class KeepUnshownSettingsTests(EditFormData, TestCase):
    def test_requirement_words_kept_on_edit(self):
        available_profiles()
        add_revision("generic", "A", "requirement_words: [shall, must, will, is to]")
        self.client.post("/profiles/generic/edit/", self.form_data("/profiles/generic/edit/", include_prefixes="4"))
        latest = Profile.objects.get(name="generic").latest
        self.assertEqual(latest.rev, "B")
        self.assertEqual(latest.settings().requirement_words, ["shall", "must", "will", "is to"])
        self.assertIn("requirement_words", latest.settings().model_fields_set)


class CarryOverFixTests(TestCase):
    def setUp(self):
        available_profiles()
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.zinc = Requirement.objects.get(spec=self.spec, req_id="C.3.4.11")

    def test_copied_tests_keep_run_time(self):
        when = timezone.now() - datetime.timedelta(days=3)
        t = ReqTest.objects.create(requirement=self.zinc, inputs={}, expected="fail", actual="fail",
                                   code_snapshot=self.zinc.code, tested_by="R. Lee")
        ReqTest.objects.filter(pk=t.pk).update(run_at=when)
        add_revision("mil-std-11991c", "A", "mode: numbered")
        new = retranslate(self.spec, "Sample (Rev A)")
        self.assertEqual(Requirement.objects.get(spec=new, req_id="C.3.4.11").tests.get().run_at, when)

    def test_changed_flags_or_strength_need_review(self):
        Requirement.objects.filter(pk=self.zinc.pk).update(status="Approved", reviewed_by="R", approved_by="Q",
                                                           flags="old flag")
        add_revision("mil-std-11991c", "A", "mode: numbered")
        new = retranslate(self.spec, "Sample (Rev A)")
        zinc = Requirement.objects.get(spec=new, req_id="C.3.4.11")
        self.assertEqual((zinc.status, zinc.carry_note), ("Draft", "translation changed"))
