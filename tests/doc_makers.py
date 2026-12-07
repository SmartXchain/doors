"""Test-only builders for small PDF, Word and PowerPoint files (no fixtures on disk)."""
from __future__ import annotations

import io


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def text_ops(lines: list[str], x: int = 72, y: int = 720, size: int = 11) -> bytes:
    """Content-stream operators drawing each line below the previous one."""
    out = [f"BT /F1 {size} Tf {size + 3} TL {x} {y} Td"]
    for line in lines:
        out.append(f"({_escape(line)}) Tj T*")
    out.append("ET")
    return ("\n".join(out) + "\n").encode("latin-1")


def grid_ops(x: int, y: int, col_widths: list[int], row_height: int, cells: list[list[str]],
             by_columns: bool = False) -> bytes:
    """A ruled table: stroked lines round every cell, text inside. (x, y) is the top-left corner.

    by_columns writes the cell text column by column, the way some PDF producers do, so a
    text reader that follows the content stream gets the table scrambled."""
    rows = len(cells)
    width = sum(col_widths)
    out = ["0.5 w"]
    for r in range(rows + 1):
        yy = y - r * row_height
        out.append(f"{x} {yy} m {x + width} {yy} l S")
    for i in range(len(col_widths) + 1):
        xx = x + sum(col_widths[:i])
        out.append(f"{xx} {y} m {xx} {y - rows * row_height} l S")
    order = [(r, c) for r in range(rows) for c in range(len(cells[r]))]
    if by_columns:
        order.sort(key=lambda rc: (rc[1], rc[0]))
    for r, c in order:
        text = cells[r][c]
        if text:
            tx = x + sum(col_widths[:c]) + 4
            ty = y - (r + 1) * row_height + 5
            out.append(f"BT /F1 10 Tf {tx} {ty} Td ({_escape(text)}) Tj ET")
    return ("\n".join(out) + "\n").encode("latin-1")


def make_pdf(pages: list[bytes]) -> bytes:
    """A minimal valid PDF: one Letter page per content stream, Helvetica as /F1."""
    n = len(pages)
    font_id = 3
    page_ids = [4 + 2 * i for i in range(n)]
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: ("<< /Type /Pages /Kids [" + " ".join(f"{p} 0 R" for p in page_ids) + f"] /Count {n} >>").encode(),
        font_id: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    }
    for pid, content in zip(page_ids, pages):
        objects[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {pid + 1} 0 R >>").encode()
        objects[pid + 1] = f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for oid in sorted(objects):
        offsets[oid] = len(out)
        out += f"{oid} 0 obj\n".encode() + objects[oid] + b"\nendobj\n"
    xref = len(out)
    size = max(objects) + 1
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    for oid in range(1, size):
        out += f"{offsets[oid]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def png_bytes() -> bytes:
    """A 1×1 PNG made in memory."""
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1, 1), "white").save(buf, format="PNG")
    return buf.getvalue()


def make_docx(blocks: list[tuple[str, object]]) -> bytes:
    """Blocks: ("h", text), ("p", text), ("table", cells), ("picture", None)."""
    import docx
    from docx.shared import Inches
    doc = docx.Document()
    for kind, value in blocks:
        if kind == "h":
            doc.add_heading(value, level=1)
        elif kind == "p":
            doc.add_paragraph(value)
        elif kind == "table":
            table = doc.add_table(rows=len(value), cols=len(value[0]))
            for r, row in enumerate(value):
                for c, text in enumerate(row):
                    table.cell(r, c).text = text
        elif kind == "picture":
            doc.add_picture(io.BytesIO(png_bytes()), width=Inches(1))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_pptx(slides: list[list[tuple[str, object]]]) -> bytes:
    """Each slide: ("text", str), ("table", cells), ("picture", None), ("chart", None), placed top to bottom."""
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
    prs = Presentation()
    blank = prs.slide_layouts[6]
    for items in slides:
        slide = prs.slides.add_slide(blank)
        top = 0.3
        for kind, value in items:
            if kind == "text":
                box = slide.shapes.add_textbox(Inches(0.5), Inches(top), Inches(8), Inches(0.5))
                box.text_frame.text = value
            elif kind == "table":
                shape = slide.shapes.add_table(len(value), len(value[0]), Inches(0.5), Inches(top),
                                               Inches(6), Inches(0.4 * len(value)))
                for r, row in enumerate(value):
                    for c, text in enumerate(row):
                        shape.table.cell(r, c).text = text
            elif kind == "picture":
                slide.shapes.add_picture(io.BytesIO(png_bytes()), Inches(0.5), Inches(top), Inches(1))
            elif kind == "chart":
                data = CategoryChartData()
                data.categories = ["A", "B"]
                data.add_series("S", (1, 2))
                slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(top),
                                       Inches(4), Inches(2), data)
            top += 1.2
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def encrypted_pdf(text: str, password: str) -> bytes:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(make_pdf([text_ops([text])]))).pages:
        writer.add_page(page)
    writer.encrypt(user_password=password, owner_password=password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()
