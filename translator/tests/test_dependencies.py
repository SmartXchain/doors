"""The document libraries are installed and pinned for the offline bundle."""
import re
import tomllib

from django.conf import settings
from django.test import SimpleTestCase


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _pinned() -> dict[str, str]:
    out = {}
    for line in (settings.BASE_DIR / "requirements.txt").read_text().splitlines():
        if "==" in line:
            name, version = line.split("==", 1)
            out[_norm(name.strip())] = version.strip()
    return out


class DependenciesTests(SimpleTestCase):
    def test_document_libraries_import(self):
        import docx  # noqa: F401
        import pdfplumber  # noqa: F401
        import pptx  # noqa: F401

    def test_requirements_pinned(self):
        pinned = _pinned()
        for name in ("pdfplumber", "pdfminer.six", "python-docx", "python-pptx", "lxml"):
            assert _norm(name) in pinned, name
        lock = tomllib.loads((settings.BASE_DIR / "uv.lock").read_text())
        locked = {_norm(p["name"]): p["version"] for p in lock["package"]
                  if p.get("source", {}).get("registry")}
        for name in ("pdfplumber", "pdfminer.six", "python-docx", "python-pptx", "lxml"):
            assert pinned[_norm(name)] == locked[_norm(name)], name
