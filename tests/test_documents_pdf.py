import pytest

from reqtool.build_requirements import segment
from reqtool.documents import ConversionError, pdf_to_rows
from reqtool.io_csv import read_rows
from reqtool.profile import load_profile
from tests.conftest import ROOT
from tests.doc_makers import encrypted_pdf, make_pdf, text_ops

NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"


def test_rows_numbered_whitespace_collapsed():
    pdf = make_pdf([text_ops(["3.1  Scope.   This applies.", "", "3.2 Next"]), text_ops(["4. Second page"])])
    rows, report = pdf_to_rows(pdf)
    assert [(r.number, r.text) for r in rows] == [
        (1, "3.1 Scope. This applies."), (2, "3.2 Next"), (3, "4. Second page")]
    assert report.kind == "pdf"
    assert report.pages == 2


def test_no_text_pages_listed():
    body = text_ops(["This page has plenty of readable text on it."])
    rows, report = pdf_to_rows(make_pdf([body, text_ops(["12"]), body]))
    assert report.no_text_pages == [2]
    assert report.pages == 3
    assert [r.text for r in rows].count("12") == 1   # its text still becomes a row


def test_all_pages_no_text_refused():
    with pytest.raises(ConversionError, match=r"no text layer \(scanned\?\)"):
        pdf_to_rows(make_pdf([b"", text_ops(["7"])]))
    try:
        pdf_to_rows(make_pdf([b""]))
    except ConversionError as exc:
        assert str(exc) == NO_TEXT


@pytest.mark.parametrize("data", [b"not a pdf", encrypted_pdf("Secret requirement text here", "pw")])
def test_unreadable_pdf(data):
    with pytest.raises(ConversionError) as exc:
        pdf_to_rows(data)
    assert str(exc.value).startswith("This file could not be read as PDF:")


def test_matches_existing_csv():
    pdf, csv = ROOT / "mil-std-11991.pdf", ROOT / "mil-std-11991.csv"
    if not pdf.exists():
        pytest.skip("mil-std-11991.pdf not in the repo root")
    profile = load_profile(ROOT / "profiles" / "mil-std-11991c.yaml")
    rows, _ = pdf_to_rows(pdf.read_bytes())
    from_pdf = {r.req_id: r.text for r in segment(rows, profile).requirements}
    from_csv = {r.req_id: r.text for r in segment(read_rows(csv), profile).requirements}
    assert len(from_pdf) == 546
    assert from_pdf == from_csv
