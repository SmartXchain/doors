from tests.conftest import ROOT

FORBIDDEN = ("11991", "MIL-STD", "assist.dla")


def test_no_spec_text_in_code():
    files = [p for p in (ROOT / "reqtool").rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    files.append(ROOT / "run.py")
    files.append(ROOT / "patterns" / "shared.yaml")
    for f in files:
        text = f.read_text(encoding="utf-8")
        for word in FORBIDDEN:
            assert word not in text, f"{f.relative_to(ROOT)} contains {word!r}"
