from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from reviews.models import DefinitionsVersion, Person, ProfileRevision
from reviews.services import available_profiles, current_definitions, import_spec

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"
NAV = ["/", "/profiles/", "/specifications/", "/data-packages/", "/definitions/", "/admin/"]


def upload(name, doc_type="Specification"):
    return import_spec(name, (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c", doc_type)


class NavigationTests(TestCase):
    def test_navbar_on_every_page(self):
        spec = upload("Spec A")
        pages = {"/": "/", "/specifications/": "/specifications/", "/data-packages/": "/data-packages/",
                 "/definitions/": "/definitions/", "/upload/": "/specifications/",
                 f"/specs/{spec.pk}/": "/specifications/", f"/specs/{spec.pk}/req/C.3.4.11/": "/specifications/"}
        for url, active in pages.items():
            html = self.client.get(url).content.decode()
            for link in NAV:
                self.assertIn(f'href="{link}"', html, f"{url} lacks {link}")
            self.assertIn(f'href="{active}" aria-current="page"', html, f"{url}: {active} not marked current")

    def test_lists_split_by_type(self):
        upload("Spec A")
        upload("ACME TDP", "Technical data package")
        specs = self.client.get("/specifications/")
        tdps = self.client.get("/data-packages/")
        self.assertContains(specs, "Spec A")
        self.assertNotContains(specs, "ACME TDP")
        self.assertContains(tdps, "ACME TDP")
        self.assertNotContains(tdps, "Spec A")
        self.assertContains(specs, 'href="/upload/?type=spec"', html=False)
        self.assertContains(tdps, 'href="/upload/?type=tdp"', html=False)
        self.assertContains(specs, "Upload file")

    def test_empty_list_prompts_upload(self):
        self.assertContains(self.client.get("/data-packages/"), "No data packages yet")

    def test_upload_preselects_type(self):
        r = self.client.get("/upload/?type=tdp")
        self.assertContains(r, '<option value="Technical data package" selected>', html=False)

    def test_home_overview(self):
        a = upload("Spec A")
        upload("ACME TDP", "Technical data package")
        a.requirements.filter(req_id="C.3.4.11").update(status="Reviewed")
        r = self.client.get("/")
        self.assertEqual(r.context["overview"]["specifications"], 1)
        self.assertEqual(r.context["overview"]["data_packages"], 1)
        self.assertEqual(r.context["overview"]["reviewed"], 1)
        self.assertEqual(r.context["overview"]["draft"], a.requirements.count() * 2 - 1)
        self.assertContains(r, f'href="/specs/{a.pk}/"', html=False)

    def test_breadcrumbs_carry_type(self):
        s = upload("Spec A")
        t = upload("ACME TDP", "Technical data package")
        self.assertContains(self.client.get(f"/specs/{s.pk}/"), 'href="/specifications/">Specifications</a>', html=False)
        self.assertContains(self.client.get(f"/specs/{t.pk}/req/C.3.4.11/"),
                            'href="/data-packages/">Data packages</a>', html=False)


class DefinitionsPageTests(TestCase):
    def test_definitions_page(self):
        d = current_definitions()
        r = self.client.get("/definitions/")
        self.assertContains(r, f"Definitions version {d.version}")
        for text in ("Mandatory", "Recommended", "Key characteristic", "fit, form, function",
                     "AS9103A", "Drawing notes and annotations"):
            self.assertContains(r, text)

    def test_definitions_escaped(self):
        d = current_definitions()
        text = d.content.replace("Binding requirement;", "<b>Binding</b> requirement;", 1)
        import hashlib
        DefinitionsVersion.objects.create(version=d.version + 1, content=text, loaded_by="test",
                                          sha256=hashlib.sha256(text.encode()).hexdigest())
        from unittest import mock
        latest = DefinitionsVersion.objects.order_by("-pk").first()
        with mock.patch("reviews.views.current_definitions", return_value=latest):
            r = self.client.get("/definitions/")
        self.assertContains(r, "&lt;b&gt;Binding&lt;/b&gt;")
        self.assertNotContains(r, "<b>Binding</b>")


class AdminTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("boss", "", "pw")

    def test_anonymous_redirected_to_login(self):
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/admin/login/", r["Location"])

    def test_admin_adds_person(self):
        self.client.force_login(self.admin)
        r = self.client.post("/admin/reviews/person/add/", {"name": "R. Lee", "role": "Engineer", "active": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Person.objects.filter(name="R. Lee", role="Engineer").exists())

    def test_revisions_read_only_in_admin(self):
        available_profiles()
        rev = ProfileRevision.objects.first()
        self.client.force_login(self.admin)
        r = self.client.post(f"/admin/reviews/profilerevision/{rev.pk}/change/", {"reason": "hacked"})
        self.assertNotEqual(ProfileRevision.objects.get(pk=rev.pk).reason, "hacked")
        self.assertEqual(self.client.get("/admin/reviews/profilerevision/add/").status_code, 403)
