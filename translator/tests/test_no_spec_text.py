from django.test import SimpleTestCase

from translator.paths import APP_DIR, DATA_DIR, SHARED_PATTERNS


FORBIDDEN = ("11991", "MIL-STD", "assist.dla")


class NoSpecTextTests(SimpleTestCase):
    def test_no_spec_text_in_code(self):
        """The engine's code and shared patterns name no particular specification.

        Profiles, the knowledge base and the tests may; they live in data/ and tests/.
        """
        skip = (DATA_DIR, APP_DIR / "tests")
        files = [p for p in APP_DIR.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                 and not any(p.is_relative_to(s) for s in skip)]
        files.append(SHARED_PATTERNS)
        for f in files:
            text = f.read_text(encoding="utf-8")
            for word in FORBIDDEN:
                assert word not in text, f"{f.relative_to(APP_DIR)} contains {word!r}"
