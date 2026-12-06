from django.conf import settings
from django.test import TestCase

from reqtool.profile import profile_from_yaml
from reviews.models import Profile
from reviews.services import available_profiles, import_spec
from reviews.tests.test_profile_models import add_revision

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


class ProfilePageTests(TestCase):
    def setUp(self):
        available_profiles()

    def test_list_columns(self):
        import_spec("S", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        r = self.client.get("/profiles/")
        for text in ("generic", "mil-std-11991c", "standard", "numbered", "Rev –", "initial import"):
            self.assertContains(r, text)
        self.assertContains(r, 'data-bs-target="#changes-mil-std-11991c"', html=False)
        self.assertContains(r, 'href="/profiles/new/"', html=False)
        mil = [row for row in r.context["rows"] if row["profile"].name == "mil-std-11991c"][0]
        self.assertEqual(mil["uploads"], 1)

    def test_changes_modal_diff(self):
        add_revision("mil-std-11991c", "A", "include_prefixes: ['C']", reason="Only appendix C is in scope")
        r = self.client.get("/profiles/")
        html = r.content.decode()
        modal = html[html.index('id="changes-mil-std-11991c"'):]
        self.assertIn("Rev A", modal)
        self.assertIn("Only appendix C is in scope", modal)
        self.assertIn("R. Lee", modal)
        self.assertIn('class="diff-add"', modal)
        self.assertIn('<li class="diff-add">+ Sections included: C</li>', modal)
        self.assertIn('<li class="diff-remove">− Sections included: 4</li>', modal)

    def test_revision_diffs_kinds(self):
        from reviews.profiles import revision_diffs
        add_revision("generic", "A", "mode: sentence")
        diffs = revision_diffs(Profile.objects.get(name="generic"))
        self.assertEqual([d["rev"] for d in diffs], ["A", "-"])     # newest first
        kinds = {k for k, _ in diffs[0]["lines"]}
        self.assertIn("add", kinds)
        self.assertTrue(all(k == "add" for k, _ in diffs[1]["lines"]))

    def test_detail_sections(self):
        r = self.client.get("/profiles/mil-std-11991c/")
        for heading in ("Document", "Finding requirements", "Text to skip", "Scope", "Areas", "Wording"):
            self.assertContains(r, heading)
        self.assertContains(r, "Prohibited materials")
        self.assertContains(r, "(?P&lt;id&gt;")
        self.assertContains(r, 'href="/profiles/mil-std-11991c/edit/"', html=False)
        self.assertContains(r, 'href="/profiles/mil-std-11991c/rev/-/"', html=False)

    def test_detail_lists_uploads_per_revision(self):
        spec = import_spec("S", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.assertContains(self.client.get("/profiles/mil-std-11991c/"), f'href="/specs/{spec.pk}/"', html=False)

    def test_old_revision_read_only(self):
        add_revision("generic", "A", "mode: sentence")
        r = self.client.get("/profiles/generic/rev/-/")
        self.assertContains(r, "Rev –")
        self.assertContains(r, "numbered")
        self.assertNotContains(r, "<form")
        self.assertContains(r, "not the current revision")

    def test_setting_escaped(self):
        add_revision("generic", "A", "heading_regex: '<script>x</script>'")
        for url in ("/profiles/generic/", "/profiles/"):
            r = self.client.get(url)
            self.assertNotContains(r, "<script>x", html=False)
            self.assertContains(r, "&lt;script&gt;x")

    def test_export_round_trip(self):
        add_revision("generic", "A", "mode: sentence")
        r = self.client.get("/profiles/generic/rev/A/export.yaml")
        self.assertEqual(r["Content-Type"], "text/yaml; charset=utf-8")
        self.assertIn('filename="generic-rev-A.yaml"', r["Content-Disposition"])
        text = r.content.decode()
        self.assertTrue(text.startswith("# generic Rev A"))
        p = profile_from_yaml(text, settings.REPO_ROOT / "profiles")
        self.assertEqual((p.revision, p.mode, p.name), ("A", "sentence", "generic"))

    def test_unknown_profile_404(self):
        self.assertEqual(self.client.get("/profiles/nope/").status_code, 404)
        self.assertEqual(self.client.get("/profiles/generic/rev/Q/").status_code, 404)
