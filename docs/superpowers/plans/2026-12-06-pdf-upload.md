# PDF, Word and PowerPoint Upload Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** **Upload file** accepts `.pdf`, `.docx` and `.pptx`. The file is converted to
row-number/text rows and then translated, stored and revision-controlled exactly like a
CSV upload. The original is kept (View PDF / Download original), and the Summary carries
a Tables note.

**Architecture:**
- A pure `reqtool/documents.py` turns bytes into `(rows, DocumentReport)` per file kind:
  - PDF text from pypdf, with tables found by pdfplumber
  - Word via python-docx
  - PowerPoint via python-pptx
- The web app's import path calls it, then runs the existing `_translate_into` unchanged.
  It also stores the original bytes, the kind and the report on `Specification`.

**Tech Stack:** Python 3.12, uv, pypdf 7.3.0, pdfplumber, python-docx, python-pptx,
Django 5.2, SQLite, Pydantic 2.

**Spec:** `docs/superpowers/specs/2026-12-06-pdf-upload-design.md`

## Global Constraints

- **Offline only.** No network calls at runtime. The only network step is the one-time
  dependency download in Task 1.
- **CSV uploads behave and produce exactly as before.** All existing tests stay green
  without changes, except the upload-page wrong-extension message, which Task 6
  changes deliberately.
- **No standards text in reqtool code** (`tests/test_no_spec_text.py`). Licensed SAE
  PDFs are never fixtures.
- **PDF text method (verified before planning):** for each page,
  `page.extract_text()`, then `.splitlines()`. Each line is whitespace-collapsed with
  `" ".join(line.split())`, and blank lines are dropped. Rows are numbered from 1 across
  the document.
  - With the unchanged mil-std-11991c profile, this gives the same 546 requirements
    with identical text as `mil-std-11991.csv`.
  - Do not use `extraction_mode="layout"`.
- **Error messages, exact text:**
  - `"This file has no text layer (scanned?); it needs OCR first"`
  - `"Old Word/PowerPoint format: save it as .docx/.pptx first"` (for `.doc`/`.ppt`)
  - `"The file must be a .csv, .pdf, .docx or .pptx file"`
  - `"The file is larger than 50 MB"`
  - `"This file could not be read as <PDF|Word|PowerPoint>: <reason>"`
- **No-text page:** a PDF page whose pypdf text has fewer than 20 non-whitespace
  characters.
- **Table cell separator** for Word and PowerPoint rows: `" | "`.
- **Commits:** subject ≤72 chars; body `What:` / `Why:` / `Who:` / `Where:`; trailer
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Write the message to the scratchpad `msg.txt` with the Write tool.
  - Then run `git add …` and `git commit -q -F <msg>` as separate commands.
- **Prompts:** edit files with the Edit/Write tools. Run test commands standalone, in the
  allowlisted forms:
  - `uv run pytest -q`
  - `uv run pytest tests/…`
  - `uv run python manage.py test reviews[.…]` (from `webapp/`)
  - `node --test tests/js/*.test.mjs`

## Review Focus

1. **Password-protected, corrupt or mislabeled files:** an encrypted PDF, a `.pdf` that
   is really text, or a `.docx` that isn't a zip. Expected: an `UploadError` with the
   "could not be read" message, never a 500. (Task 2 / Task 4 / Task 6 tests.)
2. **Extension case and old formats:** `SPEC.PDF` and `X.DOCX` are accepted; `x.doc` and
   `x.ppt` are refused with the old-format message; `x.txt` gets the "must be a …"
   message. (Task 6 test.)
3. **All pages blank versus some blank:** a PDF where every page is image-only is
   refused with the no-text message and saves nothing. One with some blank pages is
   accepted and lists them. (Task 2 and Task 6 tests.)
4. **Lists must not load the stored bytes:** the Specifications and Data packages lists
   don't read `source_file` (`.defer`). A CSV upload shows the disabled button. A
   re-translated PDF upload still opens its PDF. (Task 7 tests.)
5. **Text from the file shown on pages is escaped:** a table caption or heading
   containing `<script>` in the Tables note. (Task 7 test.)

---

### Task 1: Dependencies and offline bundle

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, `requirements.txt`, `README.md` (Install section)
- Test: `tests/test_dependencies.py`

**Interfaces:**
- Produces: importable `pdfplumber`, `docx` (python-docx) and `pptx` (python-pptx),
  pinned in `pyproject.toml` and `requirements.txt`.

- [ ] **Step 1: Write the failing test** `tests/test_dependencies.py`:
  - `test_document_libraries_import`: imports `pdfplumber`, `docx`, `pptx`.
  - `test_requirements_pinned`: every new top-level package, and every package `uv.lock`
    adds for them, appears in `requirements.txt` with `==`. At minimum: `pdfplumber`,
    `pdfminer.six`, `python-docx`, `python-pptx`, `lxml`. Compare names
    case-insensitively, with `-`, `_` and `.` treated as equal.
- [ ] **Step 2: Run** `uv run pytest tests/test_dependencies.py -q`.
  Expected: FAIL (ModuleNotFoundError).
- [ ] **Step 3: Add the libraries.**
  - Run `uv add pdfplumber python-docx python-pptx`. This is the one network step.
  - Pin the resolved versions with `==` in `pyproject.toml`, matching the existing style.
  - Add each newly locked package (from `uv.lock` / `uv pip freeze`) to
    `requirements.txt` with `==`.
- [ ] **Step 4: Run** `uv run pytest tests/test_dependencies.py -q`. Expected: PASS.
  Then run `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Offline bundle.**
  - Run `bash scripts/build_wheels.sh`.
  - Confirm that `wheels/` now holds Linux and Windows wheels (or pure `py3-none-any`
    ones) for every new package.
  - `wheels/` is git-ignored. Record the file count in the ledger.
  - In README's Install section, add one line: the new libraries are part of the bundle.
- [ ] **Step 6: Commit** `build: add pdfplumber, python-docx, python-pptx`.

### Task 2: PDF to rows and the no-text report

**Files:**
- Create: `reqtool/documents.py`, `tests/doc_makers.py`, `tests/test_documents_pdf.py`

**Interfaces:**
- Produces, in `reqtool/documents.py`:
  - `class ConversionError(ValueError)`.
  - `class TableNote(BaseModel)` with fields:
    - `label: str`, e.g. `"TABLE III"` or `"Table 2"`
    - `where: str`, e.g. `"page 14"`, `"slide 3"`, `"after 3.2 Materials"`
    - `page: int | None`, the PDF page or slide number, for links
    - `ok: bool`
    - `reason: str = ""`
  - `class DocumentReport(BaseModel)` with fields:
    - `kind: Literal["csv", "pdf", "docx", "pptx"]`
    - `pages: int = 0` (pages or slides)
    - `tables: list[TableNote] = []`
    - `no_text_pages: list[int] = []` (PDF pages)
    - `figures: list[str] = []` (Word/PowerPoint image and chart locations, e.g.
      `"picture on slide 4"`)
    - properties `tables_found` and `tables_not_extracted`
  - `pdf_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]` (tables are added in
    Task 3).
- Produces, in `tests/doc_makers.py` (test-only):
  - `make_pdf(pages: list[bytes]) -> bytes`: writes a minimal valid PDF, one page per
    content stream, with Helvetica as `/F1`.
  - `text_ops(lines: list[str], x=72, y=720, size=11) -> bytes`
  - `grid_ops(x, y, col_widths: list[int], row_height: int, cells: list[list[str]]) -> bytes`:
    stroked ruling lines, with cell text inside.
  - `encrypted_pdf(text: str, password: str) -> bytes`, using pypdf's
    `PdfWriter.encrypt`.

- [ ] **Step 1: Write the failing tests** in `tests/test_documents_pdf.py`:
  - `test_rows_numbered_whitespace_collapsed`: two pages of text, including a line with
    double spaces and a blank line, become rows 1…n with collapsed text and no blanks.
  - `test_no_text_pages_listed`: three pages, where the middle one has only `"12"`. The
    result is `no_text_pages == [2]` and `pages == 3`.
  - `test_all_pages_no_text_refused`: raises `ConversionError` with the no-text message.
  - `test_unreadable_pdf`: `b"not a pdf"` and `encrypted_pdf(...)` both raise
    `ConversionError`, with a message starting `"This file could not be read as PDF:"`.
  - `test_matches_existing_csv`:
    - Skip if `mil-std-11991.pdf` is missing.
    - Segment the PDF rows and `read_rows(mil-std-11991.csv)` with
      `load_profile(profiles/mil-std-11991c.yaml)`.
    - `{req_id: text}` is equal, with 546 requirements.
- [ ] **Step 2: Run** `uv run pytest tests/test_documents_pdf.py -q`.
  Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** `doc_makers.py` and `pdf_to_rows`.
  - Use the text method in Global Constraints.
  - Catch pypdf errors and encrypted documents (`reader.is_encrypted`) as
    `ConversionError`.
- [ ] **Step 4: Run** `uv run pytest tests/test_documents_pdf.py -q`. Expected: PASS.
  Run `uv run pytest -q`. Expected: all pass, including `test_no_spec_text`.
- [ ] **Step 5: Commit** `feat: convert PDF to row/text rows with no-text pages`.

### Task 3: PDF tables

**Files:**
- Modify: `reqtool/documents.py`
- Test: `tests/test_documents_pdf.py`

**Interfaces:**
- Consumes: `pdf_to_rows` and `TableNote` from Task 2.
- Produces: `pdf_to_rows(...)[1].tables` filled.
  - Rule, as written here: open the same bytes with pdfplumber, and on each page run
    `page.find_tables()`.
  - Each table found is a `TableNote` with:
    - `where="page N"` and `page=N`
    - `label`: the n-th caption on that page that matches `^TABLE\s+([IVXLC]+|\d+)\b`
      (from the pypdf lines), otherwise `"Table on page N"`
    - `ok=False` with a `reason` when `table.extract()` has fewer than 2 rows or fewer
      than 2 columns, or when more than half of its cells are empty or None
  - A caption with no pdfplumber table on its page or the next page is a `TableNote`
    with `ok=False` and `reason="caption found but no table could be read"`.
  - A caption label repeated on a later page (a continued table) is not a new
    caption-only note.

- [ ] **Step 1: Write the failing tests:**
  - `test_table_found_ok`: a page with caption `"TABLE I. Limits"` above a 3×3 filled
    grid gives one note: `label "TABLE I"`, `page 1`, `ok True`.
  - `test_table_mostly_empty_not_extracted`: a 3×3 grid with 7 empty cells gives
    `ok False`.
  - `test_caption_without_table`: a caption `"TABLE II. Spacing"` with plain text and no
    ruling lines gives `ok False` and the caption reason.
  - `test_continued_caption_not_doubled`: `"TABLE I"` on page 1 with a grid, and
    `"TABLE I. Limits - Continued"` on page 2 with no grid, give exactly one note.
  - `test_counts`: `tables_found` and `tables_not_extracted` match the notes.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, then `uv run pytest -q`. Expected: PASS.
  - Also run the conversion on `mil-std-11991.pdf`.
  - Record `tables_found`, `tables_not_extracted` and `no_text_pages` in the ledger as a
    real-file check.
  - Do not tune the rule to that file without a ledgered ruling.
- [ ] **Step 5: Commit** `feat: find PDF tables and flag those not extracted`.

### Task 4: Word (.docx)

**Files:**
- Modify: `reqtool/documents.py`, `tests/doc_makers.py`
- Test: `tests/test_documents_office.py`

**Interfaces:**
- Produces: `docx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]`.
  - Body elements in document order: each non-blank paragraph is a row, and each table
    row is a row of non-blank cell texts joined by `" | "` (merged cells repeated next to
    each other appear once).
  - Headers, footers and nested tables are left out.
  - Tables: `label "Table N"`, `where "after <last heading text>"` (paragraph style name
    starting `Heading`), or `"at start"`, `page None`. `ok False` with
    `reason "table has no text"` when every cell is empty.
  - Figures: each `w:drawing` in a paragraph gives
    `"picture after <last heading text>"`.
  - No text at all raises the no-text `ConversionError`. A bad zip raises
    `"This file could not be read as Word: …"`.
- Test helper: `make_docx(blocks) -> bytes` in `doc_makers.py`, built with python-docx.
  Blocks are `("h", text)`, `("p", text)`, `("table", cells)` and `("picture", None)`;
  the picture is a 1×1 PNG generated in memory.

- [ ] **Step 1: Write the failing tests:**
  - `test_docx_order_and_tables`: heading, paragraph, 2×2 table, paragraph become rows
    in that order. The table row reads `"A | B"`, and the note reads
    `"Table 1"`, `"after <heading>"`, `ok True`.
  - `test_docx_empty_table_flagged`
  - `test_docx_picture_listed`
  - `test_docx_no_text_refused`
  - `test_docx_bad_zip`
- [ ] **Step 2: Run** `uv run pytest tests/test_documents_office.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, then `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: convert Word documents to rows`.

### Task 5: PowerPoint (.pptx) and the dispatcher

**Files:**
- Modify: `reqtool/documents.py`, `tests/doc_makers.py`
- Test: `tests/test_documents_office.py`

**Interfaces:**
- Produces `pptx_to_rows(data: bytes) -> tuple[list[Row], DocumentReport]`:
  - Slides in order. Within a slide, shapes are sorted by `(top, left)`, and group
    shapes are flattened.
  - Each text frame paragraph is a row, and table rows are handled as in Word.
  - Speaker notes are left out. `pages` is the slide count.
  - Tables: `"Table on slide N"`, `where "slide N"`, `page N`, with the same empty rule.
  - Figures: `"picture on slide N"` and `"chart on slide N"`.
  - No text raises the no-text error, and a bad zip raises
    `"…could not be read as PowerPoint: …"`.
- Produces `convert_document(data: bytes, file_name: str) -> tuple[list[Row], DocumentReport]`:
  - The extension is compared case-insensitively.
  - `.pdf`, `.docx` and `.pptx` go to the functions above.
  - `.doc` and `.ppt` raise the old-format message.
  - Anything else raises the "must be a …" message. CSV is not handled here; the web
    app keeps its CSV reader.
  - More than 50 MB raises the size message.
- Test helper: `make_pptx(slides) -> bytes`, where each slide is a list of
  `("text", str)`, `("table", cells)`, `("picture", None)` and `("chart", None)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_pptx_rows_and_tables`
  - `test_pptx_figures_listed`
  - `test_pptx_no_text_refused`
  - `test_convert_document_dispatch`, covering `X.PDF`, `y.Docx`, `z.pptx`, `a.doc`,
    `b.ppt`, `c.txt` and a payload over 50 MB (built with `b"0" * (50*1024*1024+1)`)
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the file, then `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: convert PowerPoint and dispatch by file type`.

### Task 6: Web upload of documents

**Files:**
- Modify:
  - `webapp/reviews/models.py`, plus a new migration
  - `webapp/reviews/services.py`
  - `webapp/reviews/forms.py`
  - `webapp/reviews/templates/reviews/upload.html`
- Create: `webapp/reviews/tests/doc_makers.py` (shim) and
  `webapp/reviews/tests/test_document_upload.py`

**Interfaces:**
- Consumes: `convert_document` and `DocumentReport` from Task 5.
- Produces, on `Specification`:
  - `source_kind = CharField(max_length=10, default="csv")`
  - `source_file = BinaryField(null=True, editable=False)`
  - `document_report = JSONField(default=dict)` (a `DocumentReport.model_dump()`)
  - a `report` property returning `DocumentReport` or None for CSV
- Produces, in `services`:
  - `read_document(data: bytes, file_name: str) -> tuple[list[Row], str, bytes | None, dict]`
    - CSV goes through the unchanged `read_upload`, giving `"csv"`, `None` and `{}`.
    - The other types go through `convert_document`.
    - `ConversionError` becomes `UploadError` with the same message.
    - An unknown extension gets the new "must be a …" message.
  - `import_spec` uses `read_document`.
  - `_translate_into(..., source_kind="csv", source_file=None, document_report=None)`
    stores them.
  - `retranslate` passes the old upload's kind, bytes and report (it copies them).
- `webapp/reviews/tests/doc_makers.py` loads `<REPO_ROOT>/tests/doc_makers.py` by path
  (`importlib.util.spec_from_file_location`) and re-exports it. Do not import the
  top-level `tests` package.
- The upload form's file field has:
  - label `"File (CSV, PDF, Word or PowerPoint)"`
  - `accept=".csv,.pdf,.docx,.pptx"`
  - required message `"Choose a file to upload"`

- [ ] **Step 1: Write the failing tests:**
  - `test_upload_pdf_translates`: a generated PDF in mil_sample style. You may build its
    lines from `tests/fixtures/mil_sample.csv` texts. Expected:
    - the same requirement ids as uploading `mil_sample.csv`
    - `source_kind "pdf"`, with stored bytes equal to the upload
    - the stamps (`profile_revision`, `definitions`) set as for CSV
  - `test_upload_docx` and `test_upload_pptx`
  - `test_upload_extensions`: `.PDF` is accepted; `.doc`, `.ppt` and `.txt` give the
    exact messages; nothing is saved.
  - `test_upload_unreadable_pdf_no_500`
  - `test_upload_all_blank_refused`
  - `test_retranslate_keeps_original`: re-translate a PDF upload; the new upload has the
    same kind, bytes and report.
  - `test_csv_upload_unchanged`: a CSV upload gives `source_kind "csv"`, no bytes and an
    empty report.
  - Update any existing upload test that pins `"The file must be a .csv file"` on the
    **upload page** to the new message. Ledger this as a ruling. The profile Sample box
    stays CSV-only and keeps its message.
- [ ] **Step 2: Run** `uv run python manage.py test reviews.tests.test_document_upload`
  (from `webapp/`). Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Add the model fields and run `uv run python manage.py makemigrations reviews`.
  - Then implement the services, form and template changes.
- [ ] **Step 4: Run** `uv run python manage.py test reviews`, then `uv run pytest -q`.
  Expected: all pass.
- [ ] **Step 5: Commit** `feat: upload PDF, Word and PowerPoint files`.

### Task 7: View or download the original, source CSV, and the Tables note

**Files:**
- Modify:
  - `webapp/reviews/views.py`, `webapp/reviews/urls.py`
  - `webapp/reviews/templates/reviews/upload_list.html`
  - `webapp/reviews/templates/reviews/spec_detail.html`
- Test: `webapp/reviews/tests/test_document_pages.py`

**Interfaces:**
- URLs:
  - `specs/<pk>/original/` → `original_file`
    - PDF: `application/pdf`, served inline with filename `file_name`.
    - docx/pptx: an attachment with the Office MIME type.
    - CSV: 404.
  - `specs/<pk>/source.csv` → `source_csv`
    - An attachment `<file stem>-source.csv` with header `Row,Text` and one row per
      stored `SourceRow`, in number order.
    - It is readable by `read_upload` and by `run.py`.
- Lists (`_upload_list`) use `.defer("source_file")`. Each row shows one of:
  - **View PDF** (`target="_blank"`, `rel="noopener"`)
  - **Download original**
  - a disabled button with the title `"uploaded as CSV"`
- The `spec_detail` Summary, for non-CSV uploads, gets a **Tables** block with:
  - `"Tables found: N. Could not be extracted: M"`, followed by each not-extracted label
    and where.
  - `"Pages with no text (may be a table or figure): …"`, with consecutive pages
    collapsed to ranges, e.g. `31–34, 52`.
  - `"Pictures and charts (may be a table or figure): …"`
  - For PDFs, each page reference links to `original/#page=N`.
- The upload page gets a **Download source CSV** button.

- [ ] **Step 1: Write the failing tests:**
  - `test_view_pdf_inline`: content type and `inline` disposition.
  - `test_download_office_attachment`
  - `test_csv_has_no_original`: 404, plus the disabled button on the list.
  - `test_list_defers_blob`: use `assertNumQueries`, or check that `source_file` is in
    `get_deferred_fields()` on the list queryset objects from the context.
  - `test_source_csv_round_trip`: `read_upload` of the download gives the stored rows.
  - `test_tables_note`: counts, labels, a page range `"31–34"`, and the link
    `original/#page=14`.
  - `test_tables_note_escaped`: a caption containing `<script>` is escaped.
  - `test_note_absent_for_csv`
  - `test_retranslated_view_pdf`
- [ ] **Step 2: Run** `uv run python manage.py test reviews.tests.test_document_pages`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** Use a small helper `page_ranges(pages: list[int]) -> str` in
  `views.py` or a template tag.
- [ ] **Step 4: Run** `uv run python manage.py test reviews`, `uv run pytest -q` and
  `node --test tests/js/*.test.mjs`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: view originals, source CSV and tables note`.

### Task 8: README and end-to-end check

**Files:**
- Modify: `README.md` (Web app section), `webapp/README.md`

- [ ] **Step 1: Document it.**
  - Accepted file types, and how each becomes rows.
  - The Tables note and what "could not be extracted" and "no text" mean.
  - View PDF / Download original, and Download source CSV.
  - That `.doc`/`.ppt` and scanned PDFs are refused, and why.
- [ ] **Step 2: End-to-end on a scratch database**
  (`REVIEW_DB=<scratchpad>/e2e-doc.sqlite3`; migrate, then run a script with the test
  client):
  - Upload `mil-std-11991.pdf` with mil-std-11991c. Expect 546 requirements and the same
    ids as the CSV upload.
  - View PDF returns `application/pdf`.
  - The Tables note shows the Task 3 real-file numbers.
  - Re-translate after a profile revision carries over and keeps View PDF.
  - Upload a generated `.docx` and `.pptx`.
  - Record the results in the ledger.
- [ ] **Step 3: Run** all three suites. Expected: all pass.
- [ ] **Step 4: Commit** `docs: PDF, Word and PowerPoint upload`.
