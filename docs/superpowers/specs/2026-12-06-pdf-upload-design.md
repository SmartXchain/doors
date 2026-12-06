# PDF, Word and PowerPoint upload — design

Date: 2026-12-06. Status: builder check done; awaiting the user's approval.

## Intent

Customer specifications and technical data packages arrive as PDFs, and sometimes as
Word or PowerPoint files. Today someone converts each one to a two-column CSV outside
the site (how `mil-std-11991.csv` was made) before **Upload file** will take it. This
feature removes that step. The engineer uploads the original file, and the site
converts it, translates it and stores it exactly as a CSV upload, under the same
revision controls.

The project is for ITAR work: everything runs on this machine, and nothing is sent
off it.

## Goals

1. **Upload file** (the existing upload page, both document types) accepts `.pdf`,
   `.docx` and `.pptx` as well as `.csv`. Name, profile and document type are asked for
   as today.
   - `.doc` and `.ppt` (pre-2007 formats) are refused with "Save it as .docx/.pptx
     first". They are to be revisited later.
2. The file becomes rows: **column 1 is the row number, column 2 the text of that line.**
   Rows are numbered 1, 2, 3 … across the whole document, and blank lines are dropped.
   - **PDF:** one row per text line, reading pages in order, top to bottom. Page headers
     and footers are kept, because the profile's "Text to skip" settings remove them, so
     that is controlled in one place.
   - **Word:** one row per paragraph, in document order, body text and tables in the
     order they appear. Each table row becomes a row, with cells joined by " | ".
     Headers and footers are left out.
   - **PowerPoint:** slide by slide, one row per paragraph in each text box, top to
     bottom. Table rows are handled as in Word. Speaker notes are left out.
3. The rows go through the existing import unchanged: segment, classify and translate
   with the profile's **latest revision** and the **current definitions**. They are
   saved in the database with the same stamps: profile revision, data version (upload
   time) and definitions version.
   - Review, sign-off, profile revisions and re-translate with carry-over all work as
     for CSV uploads.
   - Re-translate reuses the stored rows and the same stored original file.
4. **The original file is stored in the database** with the upload.
   - The Specifications and Data packages lists get a button per row:
     - **View PDF** opens a PDF in a new browser tab (served inline as
       `application/pdf`).
     - **Download original** for Word or PowerPoint files, because browsers can't show
       them.
     - For CSV uploads the button is disabled with the hint "uploaded as CSV".
   - A re-translated upload offers the same file.
5. **Tables note** in the upload's Summary area, for example: "Tables found: 7. Could
   not be extracted: 2 (TABLE III page 14, TABLE V page 22). Pages with no text (may be
   a table or figure): 31–34, 52".
   - In a PDF, each listed page links to that page (`…/pdf/#page=14`).
   - Table text still goes into the rows, so nothing silently disappears.
   - **PDF:** a table counts as *could not be extracted* when the result is unusable.
     Examples: no cells found under a detected table area; most cells empty or merged
     into one; a "TABLE …" caption with no table found after it. The exact rule is left
     to the builder, but it must be pinned by tests.
   - **Word and PowerPoint:** the table count is exact, read from the file. Tables are
     located by "slide N", or for Word by the nearest heading before them. Images and
     charts (which hold no text) are listed as "may be a table or figure", in the same
     way as PDF pages with no text.
6. **Download source CSV** on the upload's page gives the row-number and text CSV the
   file became, so it can also be used with `run.py`.
7. **No text at all:** a file with no extractable text (for example a scanned PDF) is
   refused with "This file has no text layer (scanned?); it needs OCR first". Nothing is
   saved.
8. **Pages with no text** in an otherwise readable PDF (scanned drawings, amendments)
   are accepted and listed in the Tables note, as in goal 5. The builder decides how
   much text a page can have and still count as "no text".
9. **Acceptance on the worked example (user's choice (b)):** uploading
   `mil-std-11991.pdf` with the unchanged mil-std-11991c profile gives the same
   requirements as uploading `mil-std-11991.csv`: the same requirement numbers and the
   same text. Row numbers may differ. A test pins this. The test may be skipped when the
   PDF is missing from the repo root, since root PDFs are not committed.

## Non-goals

- OCR of scanned PDFs or images.
- `.doc` and `.ppt` (later).
- Rebuilding tables as structured data, or translating table cells as requirements in
  their own right.
- Showing Word or PowerPoint in the browser.
- A separate conversion page or tool, and a separate Django app. This goes into the
  existing `reviews` app and upload flow.

## Anti-goals (failure even if it "works")

- Any change in how CSV uploads behave or what they produce.
- Any network call, or any file leaving the machine. Bootstrap from the CDN stays the
  only approved exception.
- Reporting a table as fine when its text came out scrambled.
- Losing text without saying so (no-text pages, images and charts must be listed).
- Storing standards text in reqtool code. Existing rule: `tests/test_no_spec_text.py`.

## Constraints

- Python 3.12, uv, Django 5.2, SQLite, existing `reviews` app.
- **Libraries (user's decision):**
  - `pypdf` (already used) for PDF text lines, as the existing CSV was made, so goal 9
    holds.
  - **pdfplumber** (MIT licence, offline) for finding PDF tables and their pages. The
    builder may use it for the text instead only if goal 9 still passes.
  - **python-docx** and **python-pptx** (MIT licence, offline) for Word and PowerPoint.
  - Add the new libraries to `pyproject.toml`, `requirements.txt` and the `wheels/`
    offline bundle (Linux and Windows wheels, as for the others), so
    `install_offline.sh` works with no network. Downloading the wheels is a one-time
    step on a machine with internet (`scripts/build_wheels.sh`).
- Conversion is pure functions in reqtool (bytes and file name in; rows and a report of
  tables and no-text pages out), with no Django import, so `run.py` can use them later.
- Uploads are dev data; a fresh migration is fine (the user re-uploads).
- Public documents only in tests. Word and PowerPoint fixtures are generated by the
  tests themselves (python-docx and python-pptx can write files). PDF fixtures are small
  and either generated or cut from Distribution A standards in the repo root.
- Licensed SAE PDFs (AS9100, AS9103) must not be used as fixtures or copied.
- Commit message hook: subject ≤72 chars, What:/Why:/Who:/Where: body, Co-Authored-By
  trailer.

## Decided by the user

- Same upload button. The file is converted, translated, stored and revision-controlled
  like a CSV upload.
- View PDF button on the Specifications and Data packages lists.
- The Tables note goes in the Summary, with the number of tables, the tables that could
  not be extracted, and the pages with no text ("may be a table or figure").
- Use pdfplumber and pypdf together.
- The PDF upload gives the same requirements as the CSV for the worked example (b).
- Partly scanned PDFs are accepted, with the no-text pages listed.
- `.docx` and `.pptx` are included; `.doc` and `.ppt` are left for later.

## Left to the builder (calls marked as mine)

- Model fields: original file bytes, file kind and the report on `Specification`, for
  example a BinaryField, a CharField and a JSONField. Re-translations copy the file or
  read it from `retranslated_from`.
- My call: a maximum upload size (50 MB), with a clear error above it.
- My call: Word and PowerPoint get "Download original" rather than a viewer. Word cell
  separator " | ". Headers, footers and speaker notes are left out.
- How PDF lines are formed, and the order of columns on two-column pages, as long as
  goal 9 holds.
- The exact "could not be extracted" and "no text" thresholds, pinned by tests.
- Wording and layout, within the existing page style.
