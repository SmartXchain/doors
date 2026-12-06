from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from reviews.models import ProfileRevision
from reviews.services import available_profiles

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


def sample(name="mil_sample.csv", content=None):
    data = content if content is not None else (FIXTURES / "mil_sample.csv").read_bytes()
    return SimpleUploadedFile(name, data, content_type="text/csv")


class ProfileSampleTests(TestCase):
    def setUp(self):
        available_profiles()
        self.count = ProfileRevision.objects.count()

    def data(self, url, **changes):
        form = self.client.get(url).context["form"]
        d = {k: ("" if v is None else v) for k, v in form.initial.items()}
        d.update(changes)
        return d

    def test_suggest_fills_boxes(self):
        d = self.data("/profiles/new/", id_regex="", action="suggest", sample=sample())
        r = self.client.post("/profiles/new/", d)
        form = r.context["form"]
        self.assertIn("(?P<id>", form["id_regex"].value())
        self.assertEqual(form["mode"].value(), "numbered")
        self.assertContains(r, "Suggested from mil_sample.csv; check every box")
        self.assertEqual(ProfileRevision.objects.count(), self.count)

    def test_try_shows_results(self):
        d = self.data("/profiles/mil-std-11991c/edit/", action="try", sample=sample())
        r = self.client.post("/profiles/mil-std-11991c/edit/", d)
        self.assertContains(r, "Requirements found")
        self.assertContains(r, "C.3.4.11")
        self.assertContains(r, "Rows not assigned")
        self.assertContains(r, "Mandatory")
        self.assertEqual(r.context["trial"]["requirements"], 10)
        self.assertEqual(ProfileRevision.objects.count(), self.count)

    def test_try_uses_form_values(self):
        d = self.data("/profiles/mil-std-11991c/edit/", action="try", sample=sample(), include_prefixes="C")
        r = self.client.post("/profiles/mil-std-11991c/edit/", d)
        self.assertTrue(all(i.startswith("C") for i, _ in r.context["trial"]["first"]))

    def test_try_with_bad_regex(self):
        d = self.data("/profiles/generic/edit/", action="try", sample=sample(), heading_regex="(")
        r = self.client.post("/profiles/generic/edit/", d)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["form"].errors.get("heading_regex"))
        self.assertIsNone(r.context.get("trial"))

    def test_sample_bad_file(self):
        d = self.data("/profiles/generic/edit/", action="try", sample=sample("notes.txt", b"1,text"))
        r = self.client.post("/profiles/generic/edit/", d)
        self.assertContains(r, "The file must be a .csv file")

    def test_sample_missing(self):
        d = self.data("/profiles/generic/edit/", action="try")
        r = self.client.post("/profiles/generic/edit/", d)
        self.assertContains(r, "Choose a sample CSV file")

    def test_try_needs_no_reason(self):
        d = self.data("/profiles/generic/edit/", action="try", sample=sample(), reason="", changed_by="")
        r = self.client.post("/profiles/generic/edit/", d)
        self.assertIsNotNone(r.context.get("trial"))
