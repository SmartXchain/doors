# Offline Requirements Translator

Turns a customer's requirement list (two columns: row number, text) into
whole requirements, translates each one into code, and produces a review page
where an engineer checks every translation and records **Reviewed by** and
**Approved by** before it is ever applied to a part or assembly.

**Runs entirely on this machine.** It never opens a network connection, and
the review page loads nothing from the internet. It is built for ITAR work.
Only put data on the machine that is cleared for the machine's network.

MIL-STD-11991C (Distribution A, public release) is included as a worked
example. Nothing in the program is specific to it; each customer
specification gets its own **profile**.

## Project layout

A standard Django project, laid out as in the Django tutorial: `manage.py` at the top,
one project package for settings, and two apps. Every command, including the
translator's, runs through `manage.py`.

```
manage.py                  Django's command-line utility
reviewsite/                project package: settings.py, urls.py, wsgi.py, asgi.py
reviews/                   app: the review site (models, views, forms, templates, migrations)
  nx_scripts/              NX Open journals offered on the Scripts page
  tests/
translator/                app: the translation engine; no database tables of its own
  management/commands/     translate, suggest_profile, check_review
  templates/translator/    the self-contained HTML review page
  data/profiles/           customer profiles (YAML)
  data/patterns/           translation patterns (YAML)
  data/standards/          definitions.yaml, the knowledge base
  data/examples/           mil-std-11991.csv, the worked example
  tests/                   engine tests, fixtures/, js/ (review page logic, Node)
docs/                      design notes and plans
scripts/build_wheels.sh    fetch the offline install bundle (internet machine only)
install_offline.sh         install from wheels/ on the offline machine
```

`reviews` imports from `translator`; `translator` imports nothing from `reviews`.

## Development setup (uv)

```bash
uv sync                                         # creates .venv from pyproject.toml + uv.lock
uv run python manage.py test                    # every test, both apps
uv run python manage.py help translate
uv run python manage.py runserver 127.0.0.1:8000
```

## Install (no network)

1. On a machine **with** internet access, once: `bash scripts/build_wheels.sh`
   (fills `wheels/` with every package for Linux/WSL and Windows, Python 3.12,
   including pdfplumber, python-docx and python-pptx for PDF, Word and PowerPoint uploads).
2. Move the whole folder into the building per your site's transfer procedure.
3. On the offline machine: `bash install_offline.sh`
   (installs only from `wheels/`, then runs the tests).
4. Before each session: `. .venv/bin/activate`

## The three commands

```bash
# 1. Draft a profile for a new customer specification, then edit it
python manage.py suggest_profile customer-spec.csv > translator/data/profiles/customer-x.yaml

# 2. Build, translate, and produce the review page
python manage.py translate customer-spec.csv --profile translator/data/profiles/customer-x.yaml
#    -> out/customer-x/customer-x-requirements-review.html          (open in a browser)
#    -> out/customer-x/customer-x-requirements-review-initial.csv   (same data as CSV)
#    -> out/customer-x/customer-x-coverage-report.csv               (how much was translated)

# 3. Check a saved review (valid code, known fields, sign-off names)
python manage.py check_review customer-x-requirements-review-2026-12-06.csv
```

Example:
`python manage.py translate translator/data/examples/mil-std-11991.csv --profile translator/data/profiles/mil-std-11991c.yaml`

`check_review` exits with status 1 when it finds problems.

## Review workflow

1. Open the `.html` file in a browser (no server needed).
2. Click a requirement to see its original text with row numbers (read-only)
   next to its code. Correct the code, area, categories and notes as needed.
3. Set **Status**: Draft → Reviewed → Approved, or Rejected. Reviewed needs a
   Reviewed by name; Approved needs an Approved by name. Dates fill in
   automatically when a name is entered.
4. Press **Save** often. It downloads a CSV. To continue later, open the page
   and press **Load** with that CSV. Edits are also kept in the browser as a
   backup, and the page warns before closing with unsaved changes.
5. Run `python manage.py check_review <saved>.csv` before handing over.

"Needs manual translation" means no pattern matched. The engineer writes the
code by hand, or adds a pattern (below) so the next run covers it.

## Requirement strength and the knowledge base

`translator/data/standards/definitions.yaml` holds every definition and rule the translator uses
beyond the profile and patterns: requirement words and their strength, list
lead-ins, document types, sections that may not hold requirements, quality terms
(key characteristic, not applicable, ...) and the TDP deliverables. Its entries are
paraphrased; each names its source document in `source`. The same text and the same
file version always give the same result.

| Strength | Words (default) | Type after translation |
|---|---|---|
| Mandatory | shall, must, shall not | Data check / Evidence / Needs manual translation |
| Recommended | should, is recommended, is preferred | Recommendation (adopt with code, or mark Not applicable) |
| Permissive | may, need not, is not required, is optional | Informational, code blank |
| Declarative | will | Informational |
| Capability | can, could | Informational |
| Descriptive | none of these | Informational |

- A requirement's strength is that of its strongest sentence. List items under a
  "shall ... the following:" lead-in are Mandatory; so is text under a heading such as
  "Prohibited ...". Sections that may not hold requirements are capped.
- Descriptive or Capability text that a translation pattern still recognises (for
  example "Use of PVC insulation.") is translated and flagged
  `mandatory by pattern ...; confirm it is a requirement`.
- **Changing the file**: edit it, then bump `version`. Every upload and review CSV
  records the version (and the web app its SHA-256), so older reviews show which rules
  they were made with.
- **Per profile**: `document_kind: specification | standard | handbook` (handbooks are
  capped at Recommended) and `strength_words:` to move words between strengths, e.g.
  `strength_words: {Mandatory: [shall, must, will]}` for a customer who uses "will" as
  a requirement.

## Writing a profile

Copy `translator/data/profiles/mil-std-11991c.yaml`, which is commented line by line. A profile sets:

| Key | Purpose |
|---|---|
| `id_regex` | How a requirement starts. Named groups `id`, `rest`, optional `title` |
| `mode: sentence` | For specs without numbering: each shall/must/will sentence is a requirement |
| `heading_regex` | Section headings that end a requirement and are not kept |
| `subitem_regex` | Lettered sub-items with a title that become their own requirement |
| `remove_regexes` | Page headers, footers, page numbers |
| `include_prefixes`, `exclude_prefixes` | Which sections are in scope |
| `area_rules` | Section prefix → Parts list / Material selection / Prohibited materials / Design requirements |
| `patterns_file` | Extra patterns for this customer's wording, tried before the shared ones |
| `document_kind` | specification / standard / handbook: which sections may hold requirements |
| `strength_words` | Move requirement words between strengths (see above) |

## Adding a pattern

Patterns are plain YAML. Shared ones are in `translator/data/patterns/shared.yaml` (read its
header comment). Customer-specific ones go in the file named by the profile's
`patterns_file`. Example:

```yaml
- id: SHALL_NOT_USE
  kind: data                       # data -> rule(...), evidence -> evidence(...)
  regex: '(?i)shall not use (?P<item>[^.]+)'
  normalize: {item: lemma}         # "capacitors" -> "capacitor"
  fields:
    fail_if: 'part.type == "{item}"'
```

Field names must exist in `translator/vocabulary.py`. The tool refuses to load a
pattern that uses an unknown field. Patterns are tried in order, and the first
match wins, so the same input always gives the same code. Rerun and compare
the coverage report.

## Code format

Translations are Python-syntax calls that are read, never executed:

```python
rule("C.3.4.11",
  applies_to = ["material", "plating"],
  fail_if = material.pct["zinc"] > 20,
  unless = government_approval)
evidence("4.4.1", needs = "Documented procedure: ...", check = "manual")
manual("5.2.3")
```

## Review site

The `reviews` app: Django + SQLite, for reviewing in the browser. The navigation bar has:

| Page | What it is for |
|---|---|
| Home | Counts of uploads and of items waiting for review and approval; recent uploads |
| Profiles | Create and revise customer profiles (below) |
| Specifications / Data packages | Uploads of each document type, with **Upload file** |
| Definitions | The definitions and rules the translator applies (read-only) |
| Scripts | NX Open Python journals to download and play in NX. For now: the read-only discovery journal, which writes date-stamped CSV files of what NX and Teamcenter provide |
| Admin | Django admin: the people who may sign |

```bash
uv run python manage.py migrate                 # first time, and after model changes
uv run python manage.py createsuperuser         # once: the login for Admin only
uv run python manage.py runserver 127.0.0.1:8000   # open http://127.0.0.1:8000/
```

**Profiles on the site.** Profiles and the definitions live in the database. On first use
the site loads `translator/data/profiles/*.yaml` (each becomes **Rev –**) and records
`translator/data/standards/definitions.yaml`; after that the files are only seeds and examples.

- **New profile** starts from generic's settings; give it a name (lower-case letters,
  digits, dashes; fixed once created). **Edit** saves the **next revision** (–, A, B … Z,
  AA …) with *Changed by* and *Reason for change*; older revisions never change. **Save as
  new profile** copies one under a new name at Rev –.
- Each setting has its own box with help and an example. On a sample CSV, **Suggest from
  sample** fills the numbering and page header/footer boxes, and **Try on sample** shows the
  requirements found, unassigned rows and counts per strength. Neither saves anything.
- Saving is refused for invalid patterns, unknown areas, requirement words that drop
  shall/must, a blank reason, no change at all, or when someone saved a newer revision
  after you opened the page.
- **Changes** on the Profiles list shows what each revision added and removed.
  **Export YAML** on a revision downloads it for `manage.py translate --profile` (its revision is
  stamped in the review CSV).
- If `translator/data/standards/definitions.yaml` changes (bump its `version`), the next upload records the
  new copy; earlier uploads keep the one they used.

**Version stamps.** Every upload records its profile revision, its **data version** (upload
date and time) and the definitions version. Pages and the review CSV (`profile`,
`profile_rev`, `data_version`) show them as, for example,
`mil-std-11991c Rev A · data 2026-12-06 14:05 · definitions v8`.

**Re-translate.** When an upload's profile has a newer revision, its page offers
**Re-translate with Rev X**. That makes a new upload from the same rows; the old one and its
sign-offs are kept. A requirement whose text and automatic translation are unchanged carries
over everything (code, status, names and dates, Not applicable, key characteristic, notes,
tests); the others start at Draft with the reason and the old decisions shown. Requirements
that disappeared are listed.

**People (Admin).** Add people with a role: Engineer, Quality or Both. Once the list has
anyone in it, Reviewed by and Not applicable need an Engineer, Approved by (single or bulk)
needs Quality, and profile changes need an Engineer; other names are refused with "not in
the people list — add them in Admin". While the list is empty any typed name is accepted.
Only `/admin/` needs a login; the review pages have none yet.

- Engineers use it through Remote Desktop on this machine; it only listens on 127.0.0.1.
- **Bootstrap is loaded from the CDN** (cdn.jsdelivr.net), so the browser needs internet
  access for styling. Replace it with a local copy before it goes inside the building.
- Settings come from environment variables (for the later Docker step):
  `REVIEW_DB` (SQLite path), `REVIEW_DEBUG` (1/0), `REVIEW_SECRET_KEY`.
- Reviewed and Approved need typed names and, for `rule(...)` code, one test expected to
  pass that passed and one expected to fail that failed, on the current code. Changing the
  code makes old tests stale and sets a signed-off requirement back to Draft.
- **Upload** asks for the document type: **Specification** (customer) or **Technical data
  package**. Both are processed the same way and listed on their own page.
- **Upload file takes the customer's original document**, up to 50 MB, as well as a CSV.
  It is read on this machine and becomes numbered rows (column 1 is the row number,
  column 2 the text). From there it is translated, stored and revision-controlled
  exactly like a CSV upload.
  - **PDF:** one row per line of text, page by page. Page headers and footers stay in the
    rows; the profile's "Text to skip" removes them. The text is read with pypdf; on the
    MIL-STD-11991C example this gives the same 546 requirements as the CSV.
  - **Word (.docx):** one row per paragraph, in order. Each table row is one row, with
    its cells joined by ` | `. Headers and footers are left out.
  - **PowerPoint (.pptx):** slide by slide, top to bottom, one row per paragraph. Table
    rows are handled as in Word. Speaker notes are left out.
  - Refused with a message: old `.doc`/`.ppt` (save as .docx/.pptx first), scanned PDFs
    with no text (they need OCR first), password-protected or damaged files.
- **Tables note** (in the Summary of a PDF, Word or PowerPoint upload):
  - **Tables found:** the tables pdfplumber found in the PDF, named from their
    "TABLE IV." caption where there is one, or the exact count in Word and PowerPoint.
  - **Could not be extracted:** the cells came out empty or not as a table, or a caption
    had no table under it. Each links to its page.
  - **Text may be scrambled in the rows** (PDF): the table was read, but some of its rows
    don't appear whole, in order, on one line of the rows you review. This is usually a
    cell that wraps onto several lines, or a PDF that stores text column by column. Each
    entry gives how many table rows are affected and links to its page.
  - **Pages with no text:** in a PDF, pages with almost no text, such as scanned
    drawings. Word and PowerPoint list their pictures and charts the same way. Both are
    marked "may be a table or figure".
  - A table's text still goes into the rows as it was read, so check the listed ones
    against the original.
- **View PDF** (lists and upload page) opens the stored PDF in a new tab. Word and
  PowerPoint uploads offer **Download original** instead. **Download source CSV** gives
  the rows the file became, which can also be used with `manage.py translate`. Re-translated uploads
  keep the same original.
- Each requirement page starts with the requirement-word table, and the requirement words
  in the original text are highlighted in their strength's colour.
- **Sign-off rules (AS9100)** — engineers review one requirement at a time; quality approves:
  - Approved by must be a different person from Reviewed by (independent approval).
  - **Not applicable** needs a written justification. The engineer's Not applicable marks
    the item Reviewed with its code blank; quality then approves it. Saving code on it
    makes it Applicable and Draft again.
  - A **Recommendation** cannot be Approved while its code is still `manual(...)`: adopt it
    with code, or mark it Not applicable.
  - **Key characteristic (AS9103)** needs a KC note and a KC owner. The translator only
    suggests KCs; the engineer ticks the box.
  - **Approve informational items** on a spec page approves every Informational item that
    is already Reviewed, in one step; items reviewed under the approver's own name are
    skipped and listed.
- **Download review CSV** on a spec page gives the old columns first, then the quality
  columns (document type, strength, applicability, justification, KC, deliverable, flags,
  knowledge base version), so `python manage.py check_review <file>` works on it.
- **After updating the code**, delete `db.sqlite3` and run `python manage.py migrate`
  again: uploads are development data and are not migrated.

## Tests

```bash
python manage.py test                              # everything
python manage.py test translator                   # engine only
python manage.py test reviews                      # review site only
node --test translator/tests/js/review.test.mjs    # review page logic (Node, development only)
```

Later options already allowed for: a local language model (e.g. Google's
downloadable Gemma models) can implement the `Translator` interface in
`translator/translate.py` for requirements the patterns leave as manual. The
saved review CSV columns are fixed for a future import into PostgreSQL/Django.
