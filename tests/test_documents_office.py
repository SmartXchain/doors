import pytest

from reqtool.documents import ConversionError, docx_to_rows
from tests.doc_makers import make_docx

NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"


def test_docx_order_and_tables():
    data = make_docx([("h", "3.2 Materials"), ("p", "3.2.1 Zinc shall not exceed 15 percent."),
                      ("table", [["A", "B"], ["C", ""]]), ("p", "3.2.2 Next requirement.")])
    rows, report = docx_to_rows(data)
    assert [r.text for r in rows] == ["3.2 Materials", "3.2.1 Zinc shall not exceed 15 percent.",
                                      "A | B", "C", "3.2.2 Next requirement."]
    assert [r.number for r in rows] == [1, 2, 3, 4, 5]
    assert report.kind == "docx"
    assert [(t.label, t.where, t.page, t.ok) for t in report.tables] == [
        ("Table 1", "after 3.2 Materials", None, True)]


def test_docx_merged_cells_once():
    import io

    import docx
    doc = docx.Document()
    doc.add_paragraph("Intro text")
    table = doc.add_table(rows=1, cols=3)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Wide"
    table.cell(0, 2).text = "Right"
    buf = io.BytesIO()
    doc.save(buf)
    rows, _ = docx_to_rows(buf.getvalue())
    assert rows[-1].text == "Wide | Right"


def test_docx_empty_table_flagged():
    rows, report = docx_to_rows(make_docx([("p", "Some text"), ("table", [["", ""], ["", ""]])]))
    assert [(t.label, t.where, t.ok, t.reason) for t in report.tables] == [
        ("Table 1", "at start", False, "table has no text")]


def test_docx_picture_listed():
    _, report = docx_to_rows(make_docx([("h", "4 Drawings"), ("p", "See figure."), ("picture", None)]))
    assert report.figures == ["picture after 4 Drawings"]


def test_docx_no_text_refused():
    with pytest.raises(ConversionError) as exc:
        docx_to_rows(make_docx([("picture", None)]))
    assert str(exc.value) == NO_TEXT


def test_docx_bad_zip():
    with pytest.raises(ConversionError) as exc:
        docx_to_rows(b"this is not a zip file")
    assert str(exc.value).startswith("This file could not be read as Word:")
