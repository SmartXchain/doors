from django.test import TestCase

from reviews.models import Person, Profile, ProfileRevision
from reviews.services import available_profiles


class ProfileEditTests(TestCase):
    def setUp(self):
        available_profiles()

    def form_data(self, url, **changes):
        """The form's current values (as the page shows them) with `changes` applied."""
        form = self.client.get(url).context["form"]
        data = {k: ("" if v is None else v) for k, v in form.initial.items()}
        data.update({"changed_by": "R. Lee", "reason": "test change"})
        data.update(changes)
        return data

    def post(self, url, **changes):
        return self.client.post(url, self.form_data(url, **changes), follow=True)

    def revs(self, name):
        return [r.rev for r in Profile.objects.get(name=name).revisions.all()]

    def test_new_starts_from_generic(self):
        from reqtool.profile import load_profile
        from django.conf import settings
        generic = load_profile(settings.REPO_ROOT / "profiles" / "generic.yaml")
        form = self.client.get("/profiles/new/").context["form"]
        self.assertEqual(form.initial["id_regex"], generic.id_regex)
        self.assertEqual(form.initial.get("name", ""), "")

    def test_create_profile(self):
        r = self.post("/profiles/new/", name="acme-spec")
        self.assertEqual(self.revs("acme-spec"), ["-"])
        self.assertEqual(r.redirect_chain[-1][0], "/profiles/acme-spec/")
        self.assertContains(r, "Saved acme-spec Rev –")
        self.assertEqual(Profile.objects.get(name="acme-spec").latest.settings().name, "acme-spec")

    def test_edit_makes_new_revision(self):
        before = ProfileRevision.objects.get(profile__name="generic", rev="-")
        self.post("/profiles/generic/edit/", include_prefixes="3\n4")
        self.assertEqual(self.revs("generic"), ["-", "A"])
        latest = Profile.objects.get(name="generic").latest
        self.assertEqual(latest.settings().include_prefixes, ["3", "4"])
        self.assertEqual(latest.changed_by, "R. Lee")
        after = ProfileRevision.objects.get(pk=before.pk)
        self.assertEqual((after.settings_yaml, after.sha256), (before.settings_yaml, before.sha256))

    def test_bad_name_refused(self):
        for name in ("../x", "My Profile", "generic", ""):
            r = self.post("/profiles/new/", name=name)
            self.assertTrue(r.context["form"].errors.get("name"), name)
        self.assertEqual(Profile.objects.count(), 2)

    def test_bad_regex_refused(self):
        r = self.post("/profiles/generic/edit/", heading_regex="(")
        self.assertIn("invalid regular expression", " ".join(r.context["form"].errors["heading_regex"]))
        r = self.post("/profiles/generic/edit/", id_regex=r"^(?P<num>\d+) (?P<rest>.*)$")
        self.assertIn("id", " ".join(r.context["form"].errors["id_regex"]))
        self.assertEqual(self.revs("generic"), ["-"])

    def test_area_and_words_parsed(self):
        self.post("/profiles/generic/edit/", area_rules="C.2: Parts list\n4: Material selection",
                  strength_words="Mandatory: shall, must, will")
        s = Profile.objects.get(name="generic").latest.settings()
        self.assertEqual([(a.prefix, a.area) for a in s.area_rules], [("C.2", "Parts list"), ("4", "Material selection")])
        self.assertEqual(s.strength_words, {"Mandatory": ["shall", "must", "will"]})

    def test_bad_area_and_words_refused(self):
        r = self.post("/profiles/generic/edit/", area_rules="C.2: Spaceships")
        self.assertTrue(r.context["form"].errors.get("area_rules"))
        r = self.post("/profiles/generic/edit/", strength_words="Mandatory: will")
        self.assertIn("shall", " ".join(r.context["form"].errors["strength_words"]))
        r = self.post("/profiles/generic/edit/", strength_words="Shall-ish words")
        self.assertTrue(r.context["form"].errors.get("strength_words"))
        self.assertEqual(self.revs("generic"), ["-"])

    def test_reason_required(self):
        r = self.post("/profiles/generic/edit/", include_prefixes="4", reason=" ")
        self.assertTrue(r.context["form"].errors.get("reason"))
        self.assertEqual(self.revs("generic"), ["-"])

    def test_no_changes_refused(self):
        r = self.post("/profiles/generic/edit/")
        self.assertContains(r, "No setting changed")
        self.assertEqual(self.revs("generic"), ["-"])

    def test_conflict_refused(self):
        stale = self.form_data("/profiles/generic/edit/", include_prefixes="4")
        self.post("/profiles/generic/edit/", include_prefixes="5", changed_by="A. First")
        r = self.client.post("/profiles/generic/edit/", stale, follow=True)
        self.assertContains(r, "Rev A was saved by A. First")
        self.assertEqual(self.revs("generic"), ["-", "A"])

    def test_people_rule_on_changed_by(self):
        Person.objects.create(name="Q. Ann", role="Quality")
        r = self.post("/profiles/generic/edit/", include_prefixes="4", changed_by="Q. Ann")
        self.assertTrue(r.context["form"].errors.get("changed_by"))
        r = self.post("/profiles/generic/edit/", include_prefixes="4", changed_by="Unknown")
        self.assertIn("not in the people list — add them in Admin", " ".join(r.context["form"].errors["changed_by"]))
        Person.objects.create(name="R. Lee", role="Engineer")
        self.post("/profiles/generic/edit/", include_prefixes="4", changed_by=" r. lee ")
        self.assertEqual(self.revs("generic"), ["-", "A"])

    def test_any_name_when_no_people(self):
        self.post("/profiles/generic/edit/", include_prefixes="4", changed_by="Anybody")
        self.assertEqual(self.revs("generic"), ["-", "A"])

    def test_save_as_new_profile(self):
        r = self.post("/profiles/mil-std-11991c/save-as/", name="mil-std-11991d")
        self.assertEqual(self.revs("mil-std-11991d"), ["-"])
        old = Profile.objects.get(name="mil-std-11991c").latest.settings().model_dump()
        new = Profile.objects.get(name="mil-std-11991d").latest.settings().model_dump()
        old.pop("name"), new.pop("name")
        self.assertEqual(old, new)
        self.assertEqual(r.redirect_chain[-1][0], "/profiles/mil-std-11991d/")

    def test_edit_page_has_sections_and_help(self):
        r = self.client.get("/profiles/generic/edit/")
        for text in ("Finding requirements", "Text to skip", "Reason for change", 'name="base_rev"'):
            self.assertContains(r, text, html=False)
        self.assertNotContains(r, 'name="name"', html=False)   # fixed after creation
