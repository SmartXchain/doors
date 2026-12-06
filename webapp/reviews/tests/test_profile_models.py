import re

from django.conf import settings
from django.test import TestCase

from reqtool.knowledge import load_knowledge
from reviews.models import DefinitionsVersion, Profile, ProfileRevision, Requirement
from reviews.services import available_profiles, current_definitions, import_spec

FIXTURES = settings.REPO_ROOT / "tests" / "fixtures"


def add_revision(name: str, rev: str, extra_yaml: str, reason="test") -> ProfileRevision:
    """A new revision of `name`: the latest settings plus `extra_yaml` lines (later keys win)."""
    import hashlib
    profile = Profile.objects.get(name=name)
    text = profile.latest.settings_yaml + "\n" + extra_yaml + "\n"
    return ProfileRevision.objects.create(profile=profile, rev=rev, settings_yaml=text,
                                          sha256=hashlib.sha256(text.encode()).hexdigest(),
                                          changed_by="R. Lee", reason=reason)


class ProfileModelTests(TestCase):
    def test_seeded_on_first_use(self):
        self.assertEqual(available_profiles(), ["generic", "mil-std-11991c"])
        for p in Profile.objects.all():
            revs = list(p.revisions.all())
            self.assertEqual([r.rev for r in revs], ["-"])
            self.assertEqual(revs[0].label, "–")
            self.assertEqual(revs[0].changed_by, "initial import")
            self.assertEqual(p.latest, revs[0])
            self.assertEqual(revs[0].settings().name, p.name)

    def test_revision_insert_only(self):
        available_profiles()
        rev = ProfileRevision.objects.first()
        rev.reason = "changed"
        with self.assertRaises(ValueError):
            rev.save()
        with self.assertRaises(ValueError):
            rev.delete()

    def test_definitions_recorded_once(self):
        a, b = current_definitions(), current_definitions()
        self.assertEqual(a.pk, b.pk)
        self.assertEqual(DefinitionsVersion.objects.count(), 1)
        self.assertEqual(a.version, load_knowledge().version)
        self.assertEqual(a.knowledge().sha256, load_knowledge().sha256)

    def test_upload_records_versions(self):
        spec = import_spec("S", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        self.assertEqual(spec.profile_revision.rev, "-")
        self.assertEqual(spec.definitions.version, load_knowledge().version)
        self.assertRegex(spec.translation_version,
                         r"^mil-std-11991c Rev – · data \d{4}-\d{2}-\d{2} \d{2}:\d{2} · definitions v\d+$")
        self.assertTrue(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", spec.data_version))
        zinc = Requirement.objects.get(spec=spec, req_id="C.3.4.11")
        self.assertEqual((zinc.auto_code, zinc.auto_type, zinc.auto_translated_by),
                         (zinc.code, zinc.type, zinc.translated_by))

    def test_upload_uses_latest_revision(self):
        available_profiles()
        add_revision("mil-std-11991c", "A", "include_prefixes: ['C']")
        spec = import_spec("S", (FIXTURES / "mil_sample.csv").read_bytes(), "s.csv", "mil-std-11991c")
        ids = list(spec.requirements.values_list("req_id", flat=True))
        self.assertTrue(ids)
        self.assertTrue(all(i.startswith("C") for i in ids))
        self.assertEqual(spec.profile_revision.rev, "A")
