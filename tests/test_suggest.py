from reqtool.io_csv import read_rows
from reqtool.models import Row
from reqtool.profile import load_profile
from reqtool.suggest import suggest_profile
from tests.conftest import FIXTURES, ROOT


def _load(tmp_path, text):
    f = tmp_path / "s.yaml"
    f.write_text(text, encoding="utf-8")
    return load_profile(f)


def test_mil_footer_and_dotted_numbering(tmp_path):
    text = suggest_profile(read_rows(ROOT / "mil-std-11991.csv"), "mil")
    assert "numbering style: dotted" in text
    p = _load(tmp_path, text)
    assert any(rx.startswith("^Source:\\ https://assist\\.dla\\.mil") for rx in p.remove_regexes)
    assert p.mode == "numbered"


def test_acme_prefix_numbering_and_footer(tmp_path):
    text = suggest_profile(read_rows(FIXTURES / "acme_spec.csv"), "acme")
    assert "numbering style: PREFIX-####" in text
    p = _load(tmp_path, text)
    assert p.name == "acme"
    assert "^ACME\\ PROPRIETARY\\ \\-\\ Page\\ \\d+$" in p.remove_regexes


def test_no_numbering_gives_sentence_mode(tmp_path):
    rows = [Row(number=i, text=f"The supplier shall do thing {chr(65 + i)} well.") for i in range(5)]
    p = _load(tmp_path, suggest_profile(rows, "plain"))
    assert p.mode == "sentence"


def test_comment_gives_evidence():
    text = suggest_profile(read_rows(FIXTURES / "acme_spec.csv"), "acme")
    assert "# Repeated line seen 9 times, e.g. row 102" in text


def test_body_text_not_suggested_for_removal(tmp_path):
    p = _load(tmp_path, suggest_profile(read_rows(ROOT / "mil-std-11991.csv"), "mil"))
    for rx in p.remove_regexes:
        assert "compliance" not in rx and "requirements" not in rx and rx != "^for$", rx
    assert len(p.remove_regexes) <= 6
