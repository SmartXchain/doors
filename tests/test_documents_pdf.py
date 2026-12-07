import pytest

from reqtool.build_requirements import segment
from reqtool.documents import ConversionError, pdf_to_rows
from reqtool.io_csv import read_rows
from reqtool.profile import load_profile
from tests.conftest import ROOT
from tests.doc_makers import encrypted_pdf, grid_ops, make_pdf, text_ops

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


FILLED = [["Material", "Limit", "Note"], ["Zinc", "15 percent", "max"], ["Lead", "3 percent", "max"]]
CAPTION = "TABLE I. Limits"


def _table_page(cells, caption=CAPTION):
    return text_ops([caption, "Text above the table that is long enough."]) + grid_ops(72, 650, [120, 120, 120], 20, cells)


def test_table_found_ok():
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED)]))
    assert [(t.label, t.where, t.page, t.ok) for t in report.tables] == [("TABLE I", "page 1", 1, True)]


def test_table_mostly_empty_not_extracted():
    cells = [["Material", "", ""], ["", "", ""], ["", "", "x"]]
    _, report = pdf_to_rows(make_pdf([_table_page(cells)]))
    assert len(report.tables) == 1
    assert not report.tables[0].ok
    assert report.tables[0].reason


def test_caption_without_table():
    page = text_ops(["TABLE II. Spacing", "Values follow as plain text with no ruling lines at all."])
    _, report = pdf_to_rows(make_pdf([page]))
    assert [(t.label, t.page, t.ok, t.reason) for t in report.tables] == [
        ("TABLE II", 1, False, "caption found but no table could be read")]


def test_continued_caption_not_doubled():
    cont = text_ops(["TABLE I. Limits - Continued", "More text on the second page of the table."])
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont]))
    assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 1)]


def test_contents_and_sentences_are_not_captions():
    contents = text_ops(["LIST OF TABLES", "TABLE I. Limits. ........................................ 12",
                         "TABLE II provides the spacing values used below in the text."])
    _, report = pdf_to_rows(make_pdf([contents, _table_page(FILLED)]))
    assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 2)]


def test_uncaptioned_table_after_table_page_is_continuation():
    cont = grid_ops(72, 700, [120, 120, 120], 20, FILLED)
    other = text_ops(["Plain text page, long enough to count as text."]) + grid_ops(72, 600, [120, 120, 120], 20, FILLED)
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont, text_ops(["A page of text with no table on it."]), other]))
    assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 1), ("Table on page 4", 4)]


def test_continuation_that_fails_marks_table():
    bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED), grid_ops(72, 700, [120, 120, 120], 20, bad)]))
    assert [(t.label, t.ok) for t in report.tables] == [("TABLE I", False)]
    assert "page 2" in report.tables[0].reason


def test_appendix_label():
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED, "TABLE A-IV. Derating factors.")]))
    assert [t.label for t in report.tables] == ["TABLE A-IV"]


SCRAMBLED = "text in the rows may be scrambled: 3 of 3 table rows are split or out of order"


def test_table_scrambled_in_rows_flagged():
    page = text_ops([CAPTION, "Text above the table that is long enough."]) + grid_ops(
        72, 650, [120, 120, 120], 20, FILLED, by_columns=True)
    _, report = pdf_to_rows(make_pdf([page]))
    assert [(t.label, t.ok, t.reason) for t in report.tables] == [("TABLE I", False, SCRAMBLED)]


def test_scrambled_counted_apart():
    bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
    scrambled = text_ops(["TABLE II. Other", "Text above the table that is long enough."]) + grid_ops(
        72, 650, [120, 120, 120], 20, FILLED, by_columns=True)
    _, report = pdf_to_rows(make_pdf([_table_page(bad), scrambled]))
    assert [t.label for t in report.tables_unreadable] == ["TABLE I"]
    assert [t.label for t in report.tables_scrambled] == ["TABLE II"]
    assert len(report.tables_not_extracted) == 2


def test_scrambled_continuation_marks_table():
    cont = grid_ops(72, 700, [120, 120, 120], 20, FILLED, by_columns=True)
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont]))
    assert [(t.label, t.ok) for t in report.tables] == [("TABLE I", False)]
    assert report.tables[0].reason == SCRAMBLED + " on page 2"


def test_counts():
    bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
    page3 = text_ops(["TABLE III. Missing", "No grid here, only words on the page."])
    _, report = pdf_to_rows(make_pdf([_table_page(FILLED), _table_page(bad, "TABLE II. Other"), page3]))
    assert report.tables_found == 3
    assert [t.label for t in report.tables_not_extracted] == ["TABLE II", "TABLE III"]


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
