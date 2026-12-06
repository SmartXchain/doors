# Django Requirements Review App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local Django + SQLite + Bootstrap demo app to upload specifications, review each requirement's code translation, run saved pass/fail test cases against it, and sign off.

**Architecture:** Django project `webapp/` (project `reviewsite`, app `reviews`) beside `reqtool/`, which it imports for reading CSVs, segmentation, translation, coverage and checks. A new `reqtool/evaluate.py` runs translated code against test values by walking the AST (no `eval`). Server-rendered pages with Bootstrap 5 from the CDN; every page extends one base template with breadcrumbs.

**Tech Stack:** Python 3.12, Django 5.x, SQLite, Bootstrap 5.3 (CDN), existing `reqtool` (spaCy, Pydantic, PyYAML).

**Spec:** `docs/superpowers/specs/2026-12-06-django-review-app-design.md`

## Global Constraints

- Translated code is never passed to `eval`/`exec`; tests run in `reqtool/evaluate.py`.
- The only network access is the browser loading Bootstrap 5.3 CSS/JS from `cdn.jsdelivr.net`.
- Server binds `127.0.0.1:8000`; `ALLOWED_HOSTS = ["127.0.0.1", "localhost"]`.
- Settings from environment: `REVIEW_DB` (default `<repo>/db.sqlite3`), `REVIEW_DEBUG` (default `1`), `REVIEW_SECRET_KEY` (default a fixed dev key).
- Every page shows Bootstrap breadcrumbs; landing crumb text is `Specifications`.
- Upload failures save nothing (one transaction); an existing spec name is refused.
- Reviewed needs Reviewed by; Approved needs Approved by and the Reviewed conditions; for `rule(...)` code both need ≥1 current test expected `pass` with actual `pass` and ≥1 current test expected `fail` with actual `fail`. Rejected needs nothing. Evidence/manual code needs no tests.
- Saving changed code makes earlier tests stale and returns Reviewed/Approved to Draft with a message.
- Status values `Draft, Reviewed, Approved, Rejected`; review CSV columns = `reqtool.models.REVIEW_COLUMNS`.
- `reqtool` stays the single source of parsing/translation logic; `run.py` and the old HTML page keep working.

## Review Focus

1. A CSV whose row numbers are fine but every text cell is blank → upload refused with "no text rows", nothing saved (Task 3).
2. Test value typed as text for a number field (e.g. `20%` for `material.pct["zinc"]`) → clear "must be a number" message, no test saved (Task 1, Task 6).
3. Two browser tabs: tests run, then code edited in another tab → the status save sees stale tests and refuses Reviewed (Task 6).
4. A spec name with spaces or symbols (`ACME Rev B/2`) → URLs still work because pages use the numeric id (Task 4).
5. Requirement ids with dots and suffixes (`C.2.5.5-b`, `5.2.17.8.a`) → requirement URLs resolve (Task 5).

---

## File Structure

```
reqtool/evaluate.py                       InputSpec, TestResult, is_runnable, inputs_for, evaluate (Task 1)
tests/test_evaluate.py
webapp/manage.py
webapp/reviewsite/{__init__,settings,urls,wsgi}.py      (Task 2)
webapp/reviews/{__init__,apps,admin}.py
webapp/reviews/models.py                  Specification, SourceRow, Requirement, TestCase (Task 2)
webapp/reviews/services.py                UploadError, import_spec, spec_summary, signoff_problems (Tasks 3, 4, 5)
webapp/reviews/forms.py                   UploadForm, CodeForm, SignoffForm, NotesForm (Tasks 3-5)
webapp/reviews/views.py                   (Tasks 3-6)
webapp/reviews/urls.py
webapp/reviews/templates/reviews/base.html          Bootstrap CDN + breadcrumbs + messages (Task 2)
webapp/reviews/templates/reviews/{spec_list,upload,spec_detail,unassigned,requirement}.html
webapp/reviews/tests/{__init__,test_models,test_upload,test_spec_detail,test_requirement,test_tests_panel}.py
```

Run Django tests from `webapp/`: `python manage.py test reviews`. `webapp/manage.py` and `settings.py` put the repo root on `sys.path` so `import reqtool` works.

---

### Task 1: Test evaluator

**Files:** Create `reqtool/evaluate.py`; Test `tests/test_evaluate.py`

**Interfaces — Produces:**
- `InputSpec(key: str, kind: Literal["number","text","bool"])` (Pydantic). `key` is `ast.unparse` of the input node: `material.pct['zinc']`, `part.type`, `government_approval`, `table('TABLE A-II')`.
- `TestResult(outcome: Literal["pass","fail","error"], detail: str)`
- `is_runnable(code: str) -> bool` — True only for a parsable `rule(...)` call with a `fail_if` keyword.
- `inputs_for(code: str) -> list[InputSpec]` — inputs in `fail_if` then `unless`, first-seen order, no duplicates. Kind: subscript of `material.pct` → number; dotted field → from the `reqtool.vocabulary` model field annotation (float/Optional[float] → number, str → text); `government_approval` → bool; `table(...)` call → number.
- `evaluate(code: str, values: dict[str, object]) -> TestResult` — converts each input by kind (number: `float(str)`, error `"<key> must be a number"`; bool: truthy `True/"on"/"true"/"1"`; text: stripped string); missing or blank non-bool input → error `"Enter a value for <key>"`. Walks the AST: Constant, List, Tuple, BoolOp, UnaryOp(Not, USub), Compare (chains), BinOp(+,-,*,/), and input nodes looked up by `ast.unparse`. Any other node → error. A comparison between text and number → error `"cannot compare text with a number"`. Outcome: `fail` when `fail_if` is true and (`unless` absent or false), else `pass`; detail explains, e.g. `fail_if is true: material.pct['zinc'] > 20`.

- [ ] **Step 1: Write failing tests**

```python
ZINC = 'rule("C.3.4.11",\n  applies_to = ["material"],\n  fail_if = material.pct["zinc"] > 20,\n  unless = government_approval)'
def test_inputs_for_zinc(): assert [(i.key, i.kind) for i in inputs_for(ZINC)] == [("material.pct['zinc']","number"),("government_approval","bool")]
def test_zinc_fails_above_20(): assert evaluate(ZINC, {"material.pct['zinc']": "25"}).outcome == "fail"
def test_zinc_passes_at_20():   assert evaluate(ZINC, {"material.pct['zinc']": "20"}).outcome == "pass"
def test_unless_turns_fail_to_pass(): assert evaluate(ZINC, {"material.pct['zinc']": "25", "government_approval": "on"}).outcome == "pass"
def test_text_field_kind():     assert inputs_for('rule("X", fail_if = part.type == "vacuum tube")')[0].kind == "text"
def test_text_compare():        assert evaluate('rule("X", fail_if = part.type == "vacuum tube")', {"part.type": "vacuum tube"}).outcome == "fail"
def test_table_input():         # code with table("TABLE A-II"): inputs include ("table('TABLE A-II')","number"); 10 > 12*0.8 → fail
def test_missing_value():       r = evaluate(ZINC, {}); assert r.outcome == "error" and "material.pct['zinc']" in r.detail
def test_not_a_number():        assert "must be a number" in evaluate(ZINC, {"material.pct['zinc']": "20%"}).detail
def test_not_runnable():        assert not is_runnable('manual("X")') and not is_runnable('evidence("X", needs = "a")') and is_runnable(ZINC)
def test_no_eval_of_calls():    assert evaluate('rule("X", fail_if = __import__("os"))', {}).outcome == "error"
def test_partial_note_comment_ok(): # code with "# NOTE" line still evaluates
```

- [ ] **Step 2:** `pytest tests/test_evaluate.py -q` — Expected: FAIL (import error).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command — PASS; then `pytest -q` all green.
- [ ] **Step 5:** Commit `feat: safe evaluator for test data`.

---

### Task 2: Django project, models, base template

**Files:** Create `webapp/manage.py`, `webapp/reviewsite/*`, `webapp/reviews/{__init__,apps,admin,models,urls,views}.py`, `webapp/reviews/templates/reviews/base.html`, `webapp/reviews/tests/test_models.py`; Modify `requirements.txt` (add Django), `.gitignore` (`db.sqlite3`).

**Interfaces — Produces (models):**
- `Specification(name: CharField(200, unique), profile: CharField(100), file_name: CharField(255), uploaded_at: DateTimeField(auto_now_add), notes: TextField(blank))`; ordering `-uploaded_at`.
- `SourceRow(spec: FK(related_name="rows"), number: int, text: TextField, assigned: bool)`; ordering `number`.
- `Requirement(spec: FK(related_name="requirements"), order: int, req_id, title, source_rows, source_text, area, type, translated_by, categories="all", code: TextField, status="Draft", reviewed_by, reviewed_date: DateField(null), approved_by, approved_date: DateField(null), notes)`; unique `(spec, req_id)`; ordering `order`.
  - `tests_current() -> QuerySet[TestCase]` (code_snapshot == code)
  - `test_evidence() -> tuple[bool, bool]` — (has current expected-pass/actual-pass, has current expected-fail/actual-fail)
- `TestCase(requirement: FK(related_name="tests"), inputs: JSONField, expected: "pass"|"fail", actual: "pass"|"fail"|"error", detail: TextField, code_snapshot: TextField, tested_by: CharField, run_at: DateTimeField(auto_now_add))`; `is_current` property; ordering `-run_at`; `matches` property = expected == actual.

`base.html`: Bootstrap 5.3 CSS and bundle JS from `https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/`; navbar "Requirements Review"; `{% block breadcrumbs %}` rendered inside `<nav aria-label="breadcrumb"><ol class="breadcrumb">`; Django messages as Bootstrap alerts; `{% block content %}`.

- [ ] **Step 1:** `pip install "django>=5.1,<6"`; `pip freeze | grep -i django` → add pins to `requirements.txt` (keep `en_core_web_sm==3.8.0` line).
- [ ] **Step 2: Failing tests** (`test_models.py`): creating a spec + requirement + two tests → `test_evidence()` is `(True, True)`; after changing `code`, `tests_current()` is empty and `test_evidence()` is `(False, False)`; duplicate `(spec, req_id)` raises `IntegrityError`.
- [ ] **Step 3:** Run `cd webapp && python manage.py test reviews` — FAIL.
- [ ] **Step 4:** Implement project, settings (per Global Constraints; `INSTALLED_APPS` adds `reviews`; `TIME_ZONE` local), models, `makemigrations reviews`.
- [ ] **Step 5:** Tests PASS. Commit `feat: Django project, models and base template`.

---

### Task 3: Upload and import

**Files:** Create `webapp/reviews/services.py`, `forms.py`, `templates/reviews/upload.html`, `tests/test_upload.py`; Modify `views.py`, `urls.py`.

**Interfaces — Produces:**
- `class UploadError(Exception)` (message shown to the user)
- `available_profiles() -> list[str]` — stems of `profiles/*.yaml`, sorted, `generic` first.
- `read_upload(data: bytes, file_name: str) -> list[Row]` — checks in order, raising `UploadError`: name ends `.csv` (`"The file must be a .csv file"`); decodes (`utf-8-sig`, then `cp1252`); parsed by `csv`; any data row with < 2 columns → `"Line N: expected two columns (row number, text)"`; non-integer row number → `"Line N: row number 'x' is not a whole number"` (header on line 1 allowed); no text rows → `"The file has no rows with text"`.
- `import_spec(name: str, data: bytes, file_name: str, profile: str) -> Specification` — refuses existing name (`"A specification named 'X' already exists"`); unknown profile → `UploadError`; inside `transaction.atomic()`: segment with `reqtool.build_requirements.segment`, translate with `PatternTranslator(load_patterns(profile.patterns_path, shared), requirement_words=…)`, `to_review_records`, create `SourceRow`s (assigned = row in any requirement's rows) and `Requirement`s (order = index).
- URLs: `upload` → `/upload/`. GET form; POST success → redirect to `spec_detail` with success message; error → re-render with the message, status 200.

- [ ] **Step 1: Failing tests:** upload of `tests/fixtures/mil_sample.csv` with profile `mil-std-11991c` creates 1 spec, 10 requirements, rows; redirects to `/specs/<id>/`; `.txt` file → message "must be a .csv"; no file → form error; non-numeric row → "Line 3"; blank-text-only CSV → "no rows with text" and `Specification.objects.count() == 0`; duplicate name → "already exists"; page contains breadcrumb `Specifications` link and `Upload` active crumb.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: upload and import specifications`.

---

### Task 4: Landing page, spec detail summary, unassigned rows, export

**Files:** Create `templates/reviews/{spec_list,spec_detail,unassigned}.html`, `tests/test_spec_detail.py`; Modify `services.py`, `views.py`, `urls.py`, `forms.py`.

**Interfaces — Produces:**
- `spec_summary(spec: Specification) -> dict` with keys `rows, requirements, translated, manual, partial, unassigned, tables, by_area (list of reqtool coverage rows without "All"), status_counts (dict), pct_translated, auto_notes (list[str])`. `partial` = translated_by contains `+PARTIAL`; `tables` = requirements whose source_text contains `TABLE ` followed by an id; `auto_notes` in the order of the design (unassigned, tables, partial, manual), each only when its count > 0.
- URLs: `spec_list` `/`; `spec_detail` `/specs/<int:pk>/`; `spec_notes` POST `/specs/<int:pk>/notes/`; `unassigned` `/specs/<int:pk>/unassigned/`; `export_review` `/specs/<int:pk>/review.csv`; `export_tests` `/specs/<int:pk>/tests.csv`.
- Requirement table filters from GET `q, area, type, status`; `q` matches req_id, title, source_text, code (icontains).
- Export review CSV: header `REVIEW_COLUMNS`, dates as ISO or blank; UTF-8 BOM; filename `<slugified name>-review.csv`. Tests CSV columns `req_id, expected, actual, inputs, tested_by, run_at, current`.

- [ ] **Step 1: Failing tests:** landing lists the uploaded spec with its requirement count and an "Upload specification" link; empty landing shows a prompt to upload; spec detail shows summary numbers (`10` requirements) and the auto note about manual translation; filter `?status=Draft&q=zinc` shows C.3.4.11 only; notes POST saves and redirects; unassigned page lists unassigned rows; export review CSV header equals `REVIEW_COLUMNS` and loads with `reqtool.io_csv.read_review_csv`; spec named `ACME Rev B/2` works (URLs by id); breadcrumbs on each page.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: specs list, spec summary, unassigned rows, export`.

---

### Task 5: Requirement detail — code and sign-off

**Files:** Create `templates/reviews/requirement.html`, `tests/test_requirement.py`; Modify `services.py`, `forms.py`, `views.py`, `urls.py`.

**Interfaces — Produces:**
- `signoff_problems(req: Requirement, status: str, reviewed_by: str, approved_by: str) -> list[str]` — rules from Global Constraints; messages: `"Reviewed by is required"`, `"Approved by is required"`, `"Needs a current test expected to pass that passed"`, `"Needs a current test expected to fail that failed"`.
- `save_code(req: Requirement, code: str) -> list[str]` — returns problems from `reqtool.review.check_review([ReviewRecord(req_id=…, code=code, status="Draft")])` (refuse when any); when code changed and status in Reviewed/Approved → status `Draft`, returns info message `"Code changed: status set back to Draft; earlier tests are now stale"` via messages framework.
- URLs (`<path:req_id>` so dots/suffixes work): `requirement` `/specs/<int:pk>/req/<path:req_id>/`; POST `…/code/`, POST `…/signoff/`.
- Page: source text with row numbers (rationale lines muted italic), code form, sign-off form (status, names, dates, area, categories, notes), Previous/Next by `order`, breadcrumbs `Specifications › <spec> › <req_id> <title>`. Entering a name with an empty date sets today's date on save.

- [ ] **Step 1: Failing tests:** page renders source rows and code; `5.2.17.8.a`-style and `C.2.5.5-b`-style ids resolve; invalid code (`rule(`) refused with message, code unchanged; unknown field refused; Approved without name refused; Reviewed on a rule without tests refused with both test messages; evidence code Reviewed with name allowed; Rejected allowed without anything; code change on an Approved rule sets Draft; Previous/Next links point to neighbours.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: requirement page with code edit and sign-off rules`.

---

### Task 6: Test data panel

**Files:** Create `tests/test_tests_panel.py`; Modify `views.py`, `urls.py`, `forms.py`, `templates/reviews/requirement.html`.

**Interfaces — Consumes:** `inputs_for`, `evaluate`, `is_runnable` (Task 1); `signoff_problems` (Task 5).
**Produces:** URLs POST `…/req/<path:req_id>/tests/run/`, POST `…/tests/<int:test_id>/rerun/`, POST `…/tests/<int:test_id>/delete/`.

- Panel shown only when `is_runnable(code)`; otherwise text "No runnable code; review by reading".
- Form fields generated from `inputs_for(code)`: number/text → text input named `in_<n>` labelled with the key; bool → checkbox; plus `expected` (pass/fail radio, required) and `tested_by` (required).
- Run: `evaluate`; outcome `error` → message, nothing saved; otherwise save `TestCase(inputs={key: raw}, expected, actual, detail, code_snapshot=req.code, tested_by)` and show green "matches expected" or red "does not match expected".
- List: badge per test (expected/actual, match), inputs, tester, time, **stale** badge when not current; Re-run uses stored inputs against current code (new TestCase, keeps tester name from the form field `tested_by`); Delete removes.
- Spec table "Tests" column shows `✓ pass ✓ fail` from `test_evidence()`.

- [ ] **Step 1: Failing tests:** zinc requirement panel shows inputs `material.pct['zinc']` and `government_approval`; run 25/expected fail → saved, actual fail, match; run `20%` → "must be a number", nothing saved; missing tester → error; after one pass and one fail test, setting Reviewed with a name succeeds; edit code → tests marked stale on page and Reviewed refused again; re-run creates a current test; delete removes; evidence requirement shows "No runnable code".
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS, plus `pytest -q` for `reqtool`.
- [ ] **Step 5:** Commit `feat: test data panel with saved pass/fail tests`.

---

### Task 7: Run instructions and end-to-end check

**Files:** Modify `README.md`; Create `webapp/README.md` (short).

- [ ] **Step 1:** README section "Web app (demo)": `cd webapp && python manage.py migrate && python manage.py runserver 127.0.0.1:8000`; note Bootstrap comes from the CDN (needs internet in the browser until replaced by a local copy); environment variables; Docker later.
- [ ] **Step 2:** End-to-end by hand with the Django test client script or browser: upload `mil-std-11991.csv` with `mil-std-11991c` profile (546 requirements), open C.3.4.11, add a pass and a fail test, mark Reviewed then Approved, export CSV and run `python run.py --check-review <file>` → `OK`.
- [ ] **Step 3:** Full suites: `pytest -q`, `node --test tests/js/*.test.mjs`, `cd webapp && python manage.py test reviews` — all pass.
- [ ] **Step 4:** Commit `docs: how to run the review web app`.
