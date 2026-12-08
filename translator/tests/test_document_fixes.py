"""Final-review findings: crashes, restricted PDFs, silently lost text, zip bombs, table labels."""
import copy
import io
from unittest import mock

from django.test import SimpleTestCase

import translator.documents as documents
from translator.documents import ConversionError, convert_document, docx_to_rows, pdf_to_rows, pptx_to_rows
from translator.tests.doc_makers import grid_ops, make_docx, make_pdf, make_pptx, png_bytes, text_ops


FILLED = [["Material", "Limit", "Note"], ["Zinc", "15 percent", "max"], ["Lead", "3 percent", "max"]]
BROKEN = [["", "", ""], ["", "", ""], ["", "", "x"]]


def _save(obj) -> bytes:
    buf = io.BytesIO()
    (obj.write if hasattr(obj, "write") else obj.save)(buf)
    return buf.getvalue()


def _grid_page(lines, y=600):
    return text_ops(lines) + grid_ops(72, y, [120, 120, 120], 20, FILLED)


class DocumentFixesTests(SimpleTestCase):
    # --- 1. PowerPoint shapes python-pptx cannot classify must not crash
    def test_pptx_shape_without_geometry_is_read(self):
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.oxml.ns import qn
        from pptx.util import Inches
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(3), Inches(1))
        shape.text_frame.text = "Custom shape text shall be read."
        geom = shape._element.spPr.find(qn("a:prstGeom"))
        geom.getparent().remove(geom)
        rows, _ = pptx_to_rows(_save(prs))
        assert [r.text for r in rows] == ["Custom shape text shall be read."]

    def test_unexpected_reader_error_is_conversion_error(self):
        def boom(data):
            raise RuntimeError("library bug")
        with mock.patch.object(documents, "pptx_to_rows", boom), self.assertRaises(ConversionError) as exc:
            convert_document(b"x", "a.pptx")
        assert str(exc.exception) == "This file could not be read as PowerPoint: library bug"

    # --- 2. A PDF that only restricts printing/copying opens with no password
    def test_restriction_only_pdf_is_read(self):
        from pypdf import PdfReader, PdfWriter
        writer = PdfWriter()
        for page in PdfReader(io.BytesIO(make_pdf([text_ops(["3.1 The unit shall be read normally."])]))).pages:
            writer.add_page(page)
        writer.encrypt(user_password="", owner_password="owner-only")
        rows, _ = pdf_to_rows(_save(writer))
        assert [r.text for r in rows] == ["3.1 The unit shall be read normally."]

    # --- 3. Text and pictures must not disappear without a note
    def test_docx_content_control_text_kept(self):
        import docx
        from docx.oxml import OxmlElement
        doc = docx.Document()
        doc.add_paragraph("Before")
        para = doc.add_paragraph("Inside a content control shall be kept.")
        sdt, content = OxmlElement("w:sdt"), OxmlElement("w:sdtContent")
        sdt.append(content)
        para._p.addprevious(sdt)
        content.append(para._p)
        rows, _ = docx_to_rows(_save(doc))
        assert [r.text for r in rows] == ["Before", "Inside a content control shall be kept."]

    def test_docx_nested_table_rows_kept(self):
        import docx
        doc = docx.Document()
        doc.add_paragraph("Intro")
        outer = doc.add_table(rows=1, cols=2)
        outer.cell(0, 0).text = "Outer"
        inner = outer.cell(0, 1).add_table(rows=1, cols=2)
        inner.cell(0, 0).text = "NESTED shall text"
        inner.cell(0, 1).text = "5 kg"
        rows, report = docx_to_rows(_save(doc))
        assert "NESTED shall text | 5 kg" in [r.text for r in rows]
        assert report.tables_found == 2

    def test_docx_picture_in_table_listed(self):
        import docx
        from docx.shared import Inches
        doc = docx.Document()
        doc.add_heading("5 Drawings", level=1)
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Figure"
        table.cell(0, 1).paragraphs[0].add_run().add_picture(io.BytesIO(png_bytes()), width=Inches(1))
        _, report = docx_to_rows(_save(doc))
        assert report.figures == ["picture in Table 1 after 5 Drawings"]

    def test_pptx_placeholder_picture_listed(self):
        from pptx import Presentation
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[8])   # Picture with Caption
        slide.shapes.title.text = "Title text"
        pic = next(p for p in slide.placeholders if p.placeholder_format.type is not None
                   and "PICTURE" in str(p.placeholder_format.type))
        pic.insert_picture(io.BytesIO(png_bytes()))
        _, report = pptx_to_rows(_save(prs))
        assert report.figures == ["picture on slide 1"]

    def test_pptx_unknown_graphic_listed(self):
        from pptx.oxml.ns import qn
        from pptx import Presentation
        prs = Presentation(io.BytesIO(make_pptx([[("text", "Slide text"), ("table", [["a", "b"], ["c", "d"]])]])))
        slide = prs.slides[0]
        frame = next(s for s in slide.shapes if s.has_table)._element
        diagram = copy.deepcopy(frame)
        data = diagram.find(".//" + qn("a:graphicData"))
        data.set("uri", "http://schemas.openxmlformats.org/drawingml/2006/diagram")
        for child in list(data):
            data.remove(child)
        frame.addnext(diagram)
        _, report = pptx_to_rows(_save(prs))
        assert report.figures == ["diagram on slide 1"]

    # --- 4. Zip bombs: refuse before parsing
    def test_unzipped_size_capped(self):
        for name, data in [("a.docx", make_docx([("p", "Text")])), ("b.pptx", make_pptx([[("text", "T")]]))]:
            with self.subTest(name=name), mock.patch.object(documents, "MAX_UNZIPPED", 1000):
                with self.assertRaises(ConversionError) as exc:
                    convert_document(data, name)
                assert str(exc.exception) == "The file expands to more than 500 MB when opened"

    # --- 5. Table labels: a broken table must not show as fine
    def test_continued_caption_without_table_flags_table(self):
        first = text_ops(["TABLE III. Limits", "Text above the table that is long enough."]) + grid_ops(72, 650, [120, 120, 120], 20, FILLED)
        cont = text_ops(["TABLE III. Limits - Continued", "Rows that could not be read as a table."])
        _, report = pdf_to_rows(make_pdf([first, cont]))
        assert [(t.label, t.page, t.ok) for t in report.tables] == [("TABLE III", 1, False)]
        assert "page 2" in report.tables[0].reason

    def test_reference_lines_are_not_extra_captions(self):
        p1 = text_ops(["The unit shall meet the limits given in the next table, see",
                       "TABLE XVI. Replacement shall be possible without tools, unless"])
        p2 = _grid_page(["the procuring activity approves.", "TABLE XVI.", "TABLE XVI. Indicator lights."])
        p3 = text_ops(["Lights shall be as specified in", "TABLE XVI. Other lights are not allowed here."])
        _, report = pdf_to_rows(make_pdf([p1, p2, p3]))
        assert [(t.label, t.page, t.ok) for t in report.tables] == [("TABLE XVI", 2, True)]

    def test_continuation_above_new_caption_keeps_its_label(self):
        first = text_ops(["TABLE IV. Limits", "Text above the table that is long enough."]) + grid_ops(72, 650, [120, 120, 120], 20, FILLED)
        second = (grid_ops(72, 740, [120, 120, 120], 20, BROKEN)
                  + text_ops(["TABLE V. Other values", "Text between the two tables."], y=600)
                  + grid_ops(72, 540, [120, 120, 120], 20, FILLED))
        _, report = pdf_to_rows(make_pdf([first, second]))
        assert [(t.label, t.page, t.ok) for t in report.tables] == [("TABLE IV", 1, False), ("TABLE V", 2, True)]
