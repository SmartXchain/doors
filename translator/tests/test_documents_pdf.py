from django.conf import settings
from django.test import SimpleTestCase

from translator.build_requirements import segment
from translator.documents import ConversionError, pdf_to_rows
from translator.io_csv import read_rows
from translator.paths import PROFILES_DIR
from translator.profile import load_profile
from translator.tests.doc_makers import encrypted_pdf, grid_ops, make_pdf, text_ops
from translator.tests.support import EXAMPLE_CSV


NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"


FILLED = [["Material", "Limit", "Note"], ["Zinc", "15 percent", "max"], ["Lead", "3 percent", "max"]]
CAPTION = "TABLE I. Limits"


def _table_page(cells, caption=CAPTION):
    return text_ops([caption, "Text above the table that is long enough."]) + grid_ops(72, 650, [120, 120, 120], 20, cells)


SCRAMBLED = "text in the rows may be scrambled: 3 of 3 table rows are split or out of order"


class DocumentsPdfTests(SimpleTestCase):
    def test_rows_numbered_whitespace_collapsed(self):
        pdf = make_pdf([text_ops(["3.1  Scope.   This applies.", "", "3.2 Next"]), text_ops(["4. Second page"])])
        rows, report = pdf_to_rows(pdf)
        assert [(r.number, r.text) for r in rows] == [
            (1, "3.1 Scope. This applies."), (2, "3.2 Next"), (3, "4. Second page")]
        assert report.kind == "pdf"
        assert report.pages == 2

    def test_no_text_pages_listed(self):
        body = text_ops(["This page has plenty of readable text on it."])
        rows, report = pdf_to_rows(make_pdf([body, text_ops(["12"]), body]))
        assert report.no_text_pages == [2]
        assert report.pages == 3
        assert [r.text for r in rows].count("12") == 1   # its text still becomes a row

    def test_all_pages_no_text_refused(self):
        with self.assertRaisesRegex(ConversionError, r"no text layer \(scanned\?\)"):
            pdf_to_rows(make_pdf([b"", text_ops(["7"])]))
        try:
            pdf_to_rows(make_pdf([b""]))
        except ConversionError as exc:
            assert str(exc) == NO_TEXT

    def test_unreadable_pdf(self):
        for data in [b"not a pdf", encrypted_pdf("Secret requirement text here", "pw")]:
            with self.subTest(data=data[:20]):
                with self.assertRaises(ConversionError) as exc:
                    pdf_to_rows(data)
                assert str(exc.exception).startswith("This file could not be read as PDF:")

    def test_table_found_ok(self):
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED)]))
        assert [(t.label, t.where, t.page, t.ok) for t in report.tables] == [("TABLE I", "page 1", 1, True)]

    def test_table_mostly_empty_not_extracted(self):
        cells = [["Material", "", ""], ["", "", ""], ["", "", "x"]]
        _, report = pdf_to_rows(make_pdf([_table_page(cells)]))
        assert len(report.tables) == 1
        assert not report.tables[0].ok
        assert report.tables[0].reason

    def test_caption_without_table(self):
        page = text_ops(["TABLE II. Spacing", "Values follow as plain text with no ruling lines at all."])
        _, report = pdf_to_rows(make_pdf([page]))
        assert [(t.label, t.page, t.ok, t.reason) for t in report.tables] == [
            ("TABLE II", 1, False, "caption found but no table could be read")]

    def test_continued_caption_not_doubled(self):
        cont = text_ops(["TABLE I. Limits - Continued", "More text on the second page of the table."])
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont]))
        assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 1)]

    def test_contents_and_sentences_are_not_captions(self):
        contents = text_ops(["LIST OF TABLES", "TABLE I. Limits. ........................................ 12",
                             "TABLE II provides the spacing values used below in the text."])
        _, report = pdf_to_rows(make_pdf([contents, _table_page(FILLED)]))
        assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 2)]

    def test_uncaptioned_table_after_table_page_is_continuation(self):
        cont = grid_ops(72, 700, [120, 120, 120], 20, FILLED)
        other = text_ops(["Plain text page, long enough to count as text."]) + grid_ops(72, 600, [120, 120, 120], 20, FILLED)
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont, text_ops(["A page of text with no table on it."]), other]))
        assert [(t.label, t.page) for t in report.tables] == [("TABLE I", 1), ("Table on page 4", 4)]

    def test_continuation_that_fails_marks_table(self):
        bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED), grid_ops(72, 700, [120, 120, 120], 20, bad)]))
        assert [(t.label, t.ok) for t in report.tables] == [("TABLE I", False)]
        assert "page 2" in report.tables[0].reason

    def test_appendix_label(self):
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED, "TABLE A-IV. Derating factors.")]))
        assert [t.label for t in report.tables] == ["TABLE A-IV"]

    def test_table_scrambled_in_rows_flagged(self):
        page = text_ops([CAPTION, "Text above the table that is long enough."]) + grid_ops(
            72, 650, [120, 120, 120], 20, FILLED, by_columns=True)
        _, report = pdf_to_rows(make_pdf([page]))
        assert [(t.label, t.ok, t.reason) for t in report.tables] == [("TABLE I", False, SCRAMBLED)]

    def test_scrambled_counted_apart(self):
        bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
        scrambled = text_ops(["TABLE II. Other", "Text above the table that is long enough."]) + grid_ops(
            72, 650, [120, 120, 120], 20, FILLED, by_columns=True)
        _, report = pdf_to_rows(make_pdf([_table_page(bad), scrambled]))
        assert [t.label for t in report.tables_unreadable] == ["TABLE I"]
        assert [t.label for t in report.tables_scrambled] == ["TABLE II"]
        assert len(report.tables_not_extracted) == 2

    def test_scrambled_continuation_marks_table(self):
        cont = grid_ops(72, 700, [120, 120, 120], 20, FILLED, by_columns=True)
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED), cont]))
        assert [(t.label, t.ok) for t in report.tables] == [("TABLE I", False)]
        assert report.tables[0].reason == SCRAMBLED + " on page 2"

    def test_counts(self):
        bad = [["", "", ""], ["", "", ""], ["", "", "x"]]
        page3 = text_ops(["TABLE III. Missing", "No grid here, only words on the page."])
        _, report = pdf_to_rows(make_pdf([_table_page(FILLED), _table_page(bad, "TABLE II. Other"), page3]))
        assert report.tables_found == 3
        assert [t.label for t in report.tables_not_extracted] == ["TABLE II", "TABLE III"]

    def test_matches_existing_csv(self):
        pdf, csv = settings.BASE_DIR / "mil-std-11991.pdf", EXAMPLE_CSV
        if not pdf.exists():
            self.skipTest("mil-std-11991.pdf not in the project folder")
        profile = load_profile(PROFILES_DIR / "mil-std-11991c.yaml")
        rows, _ = pdf_to_rows(pdf.read_bytes())
        from_pdf = {r.req_id: r.text for r in segment(rows, profile).requirements}
        from_csv = {r.req_id: r.text for r in segment(read_rows(csv), profile).requirements}
        assert len(from_pdf) == 546
        assert from_pdf == from_csv
