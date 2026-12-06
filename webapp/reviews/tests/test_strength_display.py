import csv
import io

from django.conf import settings
from django.test import TestCase

from reqtool.io_csv import read_review_csv
from reqtool.models import REVIEW_COLUMNS
from reqtool.review import check_review
from reviews.models import Requirement
from reviews.services import import_spec
from reviews.templatetags.strength import highlight_strength

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
STRENGTHS = ["Mandatory", "Recommended", "Permissive", "Declarative", "Capability", "Descriptive"]


class StrengthDisplayTests(TestCase):
    def setUp(self):
        self.spec = import_spec("Sample", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.url = f"/specs/{self.spec.pk}/"

    def test_strength_table_on_requirement_page(self):
        r = self.client.get(self.url + "req/C.3.4.11/")
        for name in STRENGTHS:
            self.assertContains(r, name)
        self.assertContains(r, "MIL-STD-961E")
        self.assertContains(r, '<mark class="st-Mandatory">shall</mark>', html=False)
        self.assertContains(r, "fit, form, function")   # KC definition help

    def test_highlight_escapes(self):
        out = str(highlight_strength("<script>x</script> shall & may"))
        self.assertIn("&lt;script&gt;", out)
        self.assertIn('<mark class="st-Mandatory">shall</mark>', out)
        self.assertIn('<mark class="st-Permissive">may</mark>', out)
        self.assertIn("&amp;", out)
        self.assertNotIn("<script>", out)

    def test_spec_page_strength_tiles_and_filters(self):
        zinc = Requirement.objects.get(spec=self.spec, req_id="C.3.4.11")
        Requirement.objects.filter(pk=zinc.pk).update(strength="Recommended", type="Recommendation",
                                                      key_characteristic=True)
        r = self.client.get(self.url)
        self.assertContains(r, "Knowledge base version")
        self.assertContains(r, ">Strength</th>", html=False)
        r = self.client.get(self.url + "?strength=Recommended")
        self.assertEqual([row["req"].req_id for row in r.context["rows"]], ["C.3.4.11"])
        r = self.client.get(self.url + "?kc=yes")
        self.assertEqual([row["req"].req_id for row in r.context["rows"]], ["C.3.4.11"])

    def test_export_has_all_columns_and_checks(self):
        Requirement.objects.filter(spec=self.spec, req_id="C.3.4.11").update(
            key_characteristic=True, kc_note="Zinc varies", kc_owner="Materials")
        data = self.client.get(self.url + "review.csv").content
        header = next(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        self.assertEqual(header, REVIEW_COLUMNS)
        import pathlib
        import tempfile
        p = pathlib.Path(tempfile.mkdtemp()) / "r.csv"
        p.write_bytes(data)
        recs = {r.req_id: r for r in read_review_csv(p)}
        self.assertEqual(recs["C.3.4.11"].key_characteristic, "yes")
        self.assertEqual(recs["C.3.4.11"].kb_version, str(self.spec.kb_version))
        self.assertEqual(check_review(list(recs.values())), [])


class ProfileWordsTests(TestCase):
    """A profile that moves "will" to Mandatory is shown the same way it is classified."""
    def test_will_highlighted_as_mandatory(self):
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock
        from reviews import services
        d = Path(tempfile.mkdtemp())
        for f in services.PROFILES_DIR.glob("*.yaml"):
            shutil.copy(f, d)
        prof = d / "mil-std-11991c.yaml"
        prof.write_text(prof.read_text() + "\nstrength_words:\n  Mandatory: [shall, must, will]\n")
        with mock.patch.object(services, "PROFILES_DIR", d):
            spec = import_spec("W", b"1,5.1 Marking. The part will be marked with the part number.\n", "w.csv",
                               "mil-std-11991c")
            r = self.client.get(f"/specs/{spec.pk}/req/5.1/")
        self.assertEqual(Requirement.objects.get(spec=spec).strength, "Mandatory")
        self.assertContains(r, '<mark class="st-Mandatory">will</mark>', html=False)
        self.assertNotContains(r, '<mark class="st-Declarative">will</mark>', html=False)
