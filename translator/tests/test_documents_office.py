import io

from django.test import SimpleTestCase

from translator.documents import ConversionError, convert_document, docx_to_rows, pptx_to_rows
from translator.tests.doc_makers import make_docx, make_pdf, make_pptx, text_ops


NO_TEXT = "This file has no text layer (scanned?); it needs OCR first"


class DocumentsOfficeTests(SimpleTestCase):
    def test_docx_order_and_tables(self):
        data = make_docx([("h", "3.2 Materials"), ("p", "3.2.1 Zinc shall not exceed 15 percent."),
                          ("table", [["A", "B"], ["C", ""]]), ("p", "3.2.2 Next requirement.")])
        rows, report = docx_to_rows(data)
        assert [r.text for r in rows] == ["3.2 Materials", "3.2.1 Zinc shall not exceed 15 percent.",
                                          "A | B", "C", "3.2.2 Next requirement."]
        assert [r.number for r in rows] == [1, 2, 3, 4, 5]
        assert report.kind == "docx"
        assert [(t.label, t.where, t.page, t.ok) for t in report.tables] == [
            ("Table 1", "after 3.2 Materials", None, True)]

    def test_docx_merged_cells_once(self):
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

    def test_docx_empty_table_flagged(self):
        rows, report = docx_to_rows(make_docx([("p", "Some text"), ("table", [["", ""], ["", ""]])]))
        assert [(t.label, t.where, t.ok, t.reason) for t in report.tables] == [
            ("Table 1", "at start", False, "table has no text")]

    def test_docx_picture_listed(self):
        _, report = docx_to_rows(make_docx([("h", "4 Drawings"), ("p", "See figure."), ("picture", None)]))
        assert report.figures == ["picture after 4 Drawings"]

    def test_docx_no_text_refused(self):
        with self.assertRaises(ConversionError) as exc:
            docx_to_rows(make_docx([("picture", None)]))
        assert str(exc.exception) == NO_TEXT

    def test_pptx_rows_and_tables(self):
        data = make_pptx([[("text", "1 Scope"), ("table", [["Item", "Limit"], ["Zinc", "15%"]])],
                          [("text", "2 Requirements\nThe unit shall weigh under 5 kg.")]])
        rows, report = pptx_to_rows(data)
        assert [r.text for r in rows] == ["1 Scope", "Item | Limit", "Zinc | 15%", "2 Requirements",
                                          "The unit shall weigh under 5 kg."]
        assert report.kind == "pptx" and report.pages == 2
        assert [(t.label, t.where, t.page, t.ok) for t in report.tables] == [
            ("Table on slide 1", "slide 1", 1, True)]

    def test_pptx_order_by_position(self):
        from pptx import Presentation
        from pptx.util import Inches
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        slide.shapes.add_textbox(Inches(1), Inches(3), Inches(4), Inches(1)).text_frame.text = "Lower"
        slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = "Upper"
        buf = io.BytesIO()
        prs.save(buf)
        rows, _ = pptx_to_rows(buf.getvalue())
        assert [r.text for r in rows] == ["Upper", "Lower"]

    def test_pptx_figures_listed(self):
        _, report = pptx_to_rows(make_pptx([[("text", "Title")], [("picture", None), ("chart", None), ("text", "x")]]))
        assert report.figures == ["picture on slide 2", "chart on slide 2"]

    def test_pptx_empty_table_flagged(self):
        _, report = pptx_to_rows(make_pptx([[("text", "T"), ("table", [["", ""], ["", ""]])]]))
        assert [(t.ok, t.reason) for t in report.tables] == [(False, "table has no text")]

    def test_pptx_no_text_refused(self):
        with self.assertRaises(ConversionError) as exc:
            pptx_to_rows(make_pptx([[("picture", None)]]))
        assert str(exc.exception) == NO_TEXT

    def test_pptx_bad_zip(self):
        with self.assertRaises(ConversionError) as exc:
            pptx_to_rows(b"not a zip")
        assert str(exc.exception).startswith("This file could not be read as PowerPoint:")

    def test_convert_document_dispatch(self):
        for name, kind in [("X.PDF", "pdf"), ("y.Docx", "docx"), ("z.pptx", "pptx")]:
            with self.subTest(name=name):
                data = {"pdf": make_pdf([text_ops(["A line of requirement text long enough."])]),
                        "docx": make_docx([("p", "Text")]), "pptx": make_pptx([[("text", "Text")]])}[kind]
                rows, report = convert_document(data, name)
                assert report.kind == kind and rows

    def test_convert_document_refuses(self):
        for name, message in [
            ("a.doc", "Old Word/PowerPoint format: save it as .docx/.pptx first"),
            ("b.PPT", "Old Word/PowerPoint format: save it as .docx/.pptx first"),
            ("c.txt", "The file must be a .csv, .pdf, .docx or .pptx file"),
            ("d.csv", "The file must be a .csv, .pdf, .docx or .pptx file"),
        ]:
            with self.subTest(name=name):
                with self.assertRaises(ConversionError) as exc:
                    convert_document(b"x", name)
                assert str(exc.exception) == message

    def test_convert_document_size_limit(self):
        with self.assertRaises(ConversionError) as exc:
            convert_document(b"0" * (50 * 1024 * 1024 + 1), "big.pdf")
        assert str(exc.exception) == "The file is larger than 50 MB"

    def test_docx_bad_zip(self):
        with self.assertRaises(ConversionError) as exc:
            docx_to_rows(b"this is not a zip file")
        assert str(exc.exception).startswith("This file could not be read as Word:")
