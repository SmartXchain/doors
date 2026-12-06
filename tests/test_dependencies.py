"""The document libraries are installed and pinned for the offline bundle."""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _pinned() -> dict[str, str]:
    out = {}
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        if "==" in line:
            name, version = line.split("==", 1)
            out[_norm(name.strip())] = version.strip()
    return out


def test_document_libraries_import():
    import docx  # noqa: F401
    import pdfplumber  # noqa: F401
    import pptx  # noqa: F401


def test_requirements_pinned():
    pinned = _pinned()
    for name in ("pdfplumber", "pdfminer.six", "python-docx", "python-pptx", "lxml"):
        assert _norm(name) in pinned, name
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked = {_norm(p["name"]): p["version"] for p in lock["package"]
              if p.get("source", {}).get("registry")}
    for name in ("pdfplumber", "pdfminer.six", "python-docx", "python-pptx", "lxml"):
        assert pinned[_norm(name)] == locked[_norm(name)], name
