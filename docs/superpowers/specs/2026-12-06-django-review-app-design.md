# Django Requirements Review App — Design

Date: 2026-12-06
Status: Draft, awaiting approval
Builds on: `docs/superpowers/specs/2026-12-06-requirements-review-page-design.md`
(the offline translator, `reqtool/`, already on `main`)

## Intent and the why

The translator works, but its review page is a single HTML file per run. The
next step is a **demo web app** that other engineers use through Remote Desktop
on the user's laptop: they browse the loaded specifications, review each
requirement's code translation, **prove the code is right by running test data
against it**, and sign off. The final goal is a Docker stack; for now it runs
on the laptop.

## Decided by the user

- Django with SQLite; Bootstrap for the front end.
- **Bootstrap from the CDN for now** (the one internet dependency; to be
  replaced by a local copy before the app goes inside the building).
- Runs on the user's laptop; engineers reach it over Remote Desktop and use the
  laptop's browser. Docker later.
- Pages: landing page with the list of specifications → spec detail page
  listing every requirement → requirement detail page as before (source text,
  code, sign-off) plus **text boxes to enter test values and run the code**.
- Spec detail page starts with a **summary**: number of lines, number of
  requirements, how many are not translated, and notes such as "tables are not
  covered".
- Landing page has a button to an **upload page** for new specifications in
  CSV; the file is checked and a clear error shown if it is not a valid CSV.
- Reviewed by / Approved by are **typed names** (no logins for now).
- **Breadcrumbs on every page.**
- Test cases and their results are **saved as part of the review**, and a
  review **requires at least one passing test and one failing test**.

## Goals

1. Load specifications through the browser and keep them, their requirements,
   translations, reviews and tests in SQLite.
2. Browse: specs list → spec detail (summary + requirement table) →
   requirement detail.
3. Edit code, notes, area, categories; sign off with typed names.
4. Enter test values, run the requirement's code on them, save the test with
   its expected and actual result.
5. Enforce the sign-off rules, including the pass/fail test rule.
6. Export a spec's review as the same CSV columns as before.

## Non-goals (for now)

- Logins, permissions, multi-site use. Names are typed.
- Docker, PostgreSQL. (Settings read the database path and debug flag from
  environment variables so the Docker step is easy.)
- Writing or editing profiles and patterns in the browser (still files).
- Checking whole drawings or parts lists (that is the later checker).
- Offline Bootstrap (later; see decision above).
- Deleting a specification in the browser (upload under a new name instead).

## Anti-goals (failure even if it works)

- A requirement shown as Reviewed or Approved whose tests were run against
  **different code** than it has now.
- Running translated code with Python's `eval`/`exec`. Tests run in a small
  evaluator that only understands the allowed fields and comparisons.
- An uploaded file that fails a check being half-saved.
- Overwriting an existing specification's review by uploading again.
- Losing the link from a requirement to its source rows.
- Any network access other than the browser fetching Bootstrap from the CDN.

## Constraints

- Reuse `reqtool/` for reading CSVs, profiles, segmentation, translation,
  coverage and review checks. The Django app does not reimplement them.
- Python 3.12; Django 5.x added to `requirements.txt` and to the offline
  wheels.
- Local only: `python manage.py runserver 127.0.0.1:8000`.

## Pages

Every page has Bootstrap breadcrumbs.

### 1. Specifications (landing) — `/`
Breadcrumb: **Specifications**
- Table: name, profile, uploaded date, rows, requirements, % translated, review
  progress (Draft / Reviewed / Approved / Rejected counts).
- Click a name → spec detail.
- **Upload specification** button → upload page.

### 2. Upload — `/upload/`
Breadcrumb: Specifications › **Upload**
- Fields: specification name (required, unique), CSV file (required), profile
  (dropdown of `profiles/*.yaml`, default `generic`).
- Checks, each with a clear message, nothing saved on failure:
  - a file was provided;
  - extension is `.csv`;
  - it decodes as UTF-8 (with or without BOM) or Windows-1252;
  - it parses as CSV with at least two columns;
  - every row number is a whole number (message names the line);
  - at least one row has text;
  - the name is not already used.
- On success: rows stored, requirements built and translated, then redirect to
  the spec detail page with a success message.

### 3. Spec detail — `/specs/<id>/`
Breadcrumb: Specifications › **<spec name>**

**Summary card** at the top:
- Rows in the file; requirements found; translated (data check + evidence);
  need manual translation; partial translations; unassigned rows.
- Per-area coverage table (same numbers as the coverage report).
- **Automatic notes**, generated from the data:
  - "N rows are not assigned to any requirement" (with a link to view them);
  - "N requirements refer to tables (TABLE …) whose values are not translated";
  - "N translations are partial: some 'shall' sentences were not translated";
  - "N requirements need manual translation".
- **Engineer notes**: free text, editable and saved.
- **Download review CSV** button.

**Requirement table**: Requirement (number + title) · Rows · Area · Type ·
Translated by · Status · Tests (e.g. "1 pass / 1 fail ✓") · Reviewed by ·
Approved by. Search box and filters for Area, Type, Status (query string, so
filtered views can be bookmarked). Click a row → requirement detail.

Sub-page **Unassigned rows** — `/specs/<id>/unassigned/`
Breadcrumb: Specifications › <spec> › **Unassigned rows**.

### 4. Requirement detail — `/specs/<id>/req/<req_id>/`
Breadcrumb: Specifications › <spec> › **<req_id> <title>**
- **Original text** with row numbers, read-only; rationale set apart.
- **Code translation**: editable textarea, Save. Saving checks the code with
  `reqtool` (`check_review` rules: valid syntax, known fields) and refuses
  invalid code with the message.
- **Sign-off**: Status, Reviewed by, Reviewed date, Approved by, Approved date,
  Area, Applies to equipment categories, Reviewer notes. Save.
- **Test data panel** (below):
  - One text box per input the code uses, built from the code: e.g.
    `material.pct["zinc"]`, `plating.spec`, `government_approval`
    (checkbox), `table("TABLE A-II")` (the factor to use).
  - "Expected result": Pass / Fail.
  - **Run test** → shows the actual result and saves the test case:
    inputs, expected, actual, match yes/no, the code it ran against, date,
    and the tester's typed name.
  - List of saved tests with green/red badges; tests run against older code are
    marked **stale** and can be re-run with one click; delete a test.
- **Previous / Next requirement** links (in the spec's order).

## Test evaluation

`reqtool/evaluate.py`: `evaluate(code: str, values: dict) -> TestResult`.
- Parses the code with `ast` and walks only the allowed nodes (the same set
  `check_expression` allows). No `eval`/`exec`.
- `rule(...)`: result is **Fail** when `fail_if` is true and `unless` (if
  present) is false; otherwise **Pass**. "Pass" means the entered design
  meets the requirement; "Fail" means it violates it.
- `evidence(...)` and `manual(...)`: not runnable; the panel says so and
  offers no Run button.
- Missing input → error naming the input; nothing saved.
- Inputs: typed from `reqtool/vocabulary.py` (number fields must be numbers,
  with a message otherwise), text as text, `government_approval` as a
  checkbox; `material.pct["zinc"]` style subscripts are separate inputs.

## Sign-off rules

- **Reviewed** needs Reviewed by **and**, for `rule(...)` code, at least one
  saved test expected **Pass** that passed and one expected **Fail** that
  failed, both run against the current code.
- **Approved** needs Approved by and everything Reviewed needs.
- `evidence(...)` and `manual(...)` need no tests; the page says
  "No runnable code; review by reading".
- **Changing the code** after tests were run marks those tests stale; if the
  requirement was Reviewed or Approved it returns to Draft, with a message
  saying why.
- **Rejected** needs no tests or names (it sends the translation back).
- A save that breaks a rule is refused with the reason; nothing is half-saved.

## Data (SQLite)

- `Specification`: name (unique), profile name, original file name, uploaded
  at, engineer notes.
- `SourceRow`: specification, row number, text, assigned (bool).
- `Requirement`: specification, order, req_id, title, source_rows,
  source_text, area, type, translated_by, categories, code, status,
  reviewed_by, reviewed_date, approved_by, approved_date, notes.
  Unique (specification, req_id).
- `TestCase`: requirement, inputs (JSON), expected (pass/fail), actual
  (pass/fail/error), detail message, code snapshot, tested by, run at.
  `is_current` = code snapshot equals the requirement's code.

## Export

**Download review CSV** writes the existing columns
(`req_id, title, source_rows, … notes`) so it loads into the old page and
`run.py --check-review`. Test cases export as a second CSV
(`req_id, expected, actual, inputs, tested_by, run_at, current`).

## Builder's calls (check them)

- Project layout: Django project `webapp/` with one app `reviews/`, next to
  `reqtool/`; database file `db.sqlite3` (git-ignored).
- The pass/fail test rule applies only to `rule(...)` code; evidence and
  manual items are reviewed by reading.
- Editing code drops a signed-off requirement back to Draft.
- Profile chosen from a dropdown of existing profile files.
- A tester name field on the test panel (typed, like the sign-off names), required.
- No delete-specification button in the demo, to avoid losing a review by accident.
- Previous/Next links on the requirement page.
- The old single-file review page and `run.py` stay as they are.

## Left to the builder

- Page styling within Bootstrap defaults.
- Exact wording of messages and automatic notes.
- Pagination or not for the requirement table (546 rows is fine on one page).
