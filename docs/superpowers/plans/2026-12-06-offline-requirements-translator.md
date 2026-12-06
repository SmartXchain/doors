# Offline Requirements Translator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An offline Python tool that turns any customer's row/text requirement CSV into whole requirements, translates them into code with spaCy plus editable patterns, and produces a self-contained HTML review page with Reviewed by / Approved by sign-off and CSV save/load.

**Architecture:** A small package `reqtool/` with one module per stage: read rows → segment into requirements (driven by a per-specification YAML profile) → translate with an ordered pattern library (shared + profile) → write coverage report and review CSV → render one self-contained HTML page. `run.py` wires the stages. Nothing specification-specific is in code; MIL-STD-11991C lives only in `profiles/mil-std-11991c.yaml` and test fixtures.

**Tech Stack:** Python 3.12, spaCy 3.8 + `en_core_web_sm`, Pydantic 2, PyYAML, pytest; plain HTML/JS (no libraries) for the page; Node (dev only) for JS unit tests.

**Spec:** `docs/superpowers/specs/2026-12-06-requirements-review-page-design.md`

## Global Constraints

- No network access at run time: no web calls, telemetry, model downloads, or external fonts/scripts in the HTML.
- Same input → same output, every run, every machine (fixed pattern order, pinned spaCy model version).
- Unmatched requirements get code `manual("<req id>")` and type "Needs manual translation"; never a weak guess.
- Source requirement text is read-only in the page; every requirement keeps all its source row numbers.
- Status "Reviewed" requires Reviewed by; "Approved" requires Approved by.
- Program code contains no specification-specific text (`11991`, `MIL-STD`, `assist.dla`).
- Code translations are valid Python syntax, read later with `ast`, never executed.
- Saved CSV columns, in order: `req_id, title, source_rows, source_text, area, type, translated_by, categories, code, status, reviewed_by, reviewed_date, approved_by, approved_date, notes`.
- `source_rows` format: `7102-7104;7110`.
- Area values: `Parts list`, `Material selection`, `Prohibited materials`, `Design requirements`, `Other`.
- Type values: `Data check`, `Evidence`, `Needs manual translation`.
- Status values: `Draft`, `Reviewed`, `Approved`, `Rejected`.
- Installs offline from `wheels/` with `pip install --no-index --find-links wheels/`.
- Development uses only the public MIL-STD-11991C example; no ITAR data enters this repository.

## Review Focus

1. A customer CSV exported from Excel in Windows-1252, not UTF-8 → it still reads, with accented and special characters intact (Task 1).
2. Captured text containing `"` or `\` (e.g. `12" connectors`) → the generated code is still valid Python (Task 6).
3. Requirement text containing `</script>`, `<` or `&` → the page renders it as text and does not break (Task 9).
4. A customer CSV with blank text rows, extra columns, or a non-numeric row number → blanks skipped, extra columns ignored, a clear error naming the line for a bad row number (Task 1).
5. Loading a saved CSV from an older run or another spec → edits merge by `req_id`, and the page lists any `req_id`s it could not match instead of dropping them silently (Task 9).

---

## File Structure

```
run.py                         CLI entry (Task 11)
requirements.txt               pinned dependencies (Task 1)
install_offline.sh             offline install (Task 12)
scripts/build_wheels.sh        prepares wheels/ on an internet machine (Task 12)
reqtool/__init__.py
reqtool/models.py              Row, Requirement, Translation, ReviewRecord, REVIEW_COLUMNS, format_rows (Task 1)
reqtool/io_csv.py              read_rows, write_review_csv, read_review_csv (Tasks 1, 8)
reqtool/profile.py             Profile, AreaRule, load_profile (Task 2)
reqtool/build_requirements.py  build_requirements (Task 3)
reqtool/vocabulary.py          Part, Material, Plating, Assembly, FIELDS, FUNCTIONS, ELEMENT_ALIASES, check_expression (Task 4)
reqtool/nlp.py                 get_nlp (Task 5)
reqtool/patterns.py            Pattern, load_patterns (Task 5)
reqtool/translate.py           Translator, PatternTranslator (Task 6)
reqtool/coverage.py            coverage_table, write_coverage_csv, coverage_summary (Task 7)
reqtool/review.py              to_review_records, check_review (Task 8)
reqtool/review_page.py         render_review_page (Task 9)
reqtool/templates/review.html  page skeleton (Task 9)
reqtool/templates/review.js    page logic, pure functions testable in Node (Task 9)
reqtool/suggest.py             suggest_profile (Task 10)
patterns/shared.yaml           shared pattern library (Task 5)
profiles/generic.yaml          generic profile (Task 2)
profiles/mil-std-11991c.yaml   worked example profile (Task 2)
tests/fixtures/mil_sample.csv  ~60 real rows cut from mil-std-11991.csv (Task 1)
tests/fixtures/acme_spec.csv   made-up second spec, REQ-#### numbering (Task 11)
tests/fixtures/acme.yaml       its profile (Task 11)
tests/js/review.test.mjs       Node tests for review.js (Task 9)
tests/test_*.py
```

---

### Task 1: Project setup, models, reading the row/text CSV

**Files:**
- Create: `.gitignore` (`.venv/`, `wheels/`, `out/`, `.superpowers/`, `__pycache__/`), `requirements.txt`, `reqtool/__init__.py`, `reqtool/models.py`, `reqtool/io_csv.py`, `tests/fixtures/mil_sample.csv`
- Test: `tests/test_io_rows.py`, `tests/test_models.py`

**Interfaces:**
- Produces:
  - `Row(number: int, text: str)` (Pydantic)
  - `Requirement(req_id: str, title: str, lines: list[Row], rationale: list[Row] = [], area: str = "Other")` with properties `rows -> list[int]` (all row numbers of `lines` + `rationale`, sorted) and `text -> str` (`lines` texts joined by one space)
  - `Translation(req_id: str, type: str, translated_by: str, code: str)`
  - `ReviewRecord` with the 15 fields of `REVIEW_COLUMNS`, all `str`; defaults `categories="all"`, `status="Draft"`, others `""`
  - `REVIEW_COLUMNS: list[str]` (order from Global Constraints)
  - `format_rows(rows: list[int]) -> str`
  - `read_rows(path: Path) -> list[Row]`

- [ ] **Step 1: Set up repository and environment**

```bash
cd /home/hgarza/doors && git init
python3 -m venv .venv && . .venv/bin/activate
pip install "spacy>=3.8,<3.9" "pydantic>=2,<3" pyyaml pypdf pytest
python -m spacy download en_core_web_sm
pip freeze > requirements.txt
```
Expected: `python -c "import spacy; spacy.load('en_core_web_sm')"` exits 0. Check `requirements.txt` pins `en-core-web-sm` and `spacy` exact versions.

- [ ] **Step 2: Create fixture** — copy header + rows 2829–2845, 6697–6703, 6753–6757, 7001–7006, 7094–7110 and one TOC line (row 536) from `mil-std-11991.csv` into `tests/fixtures/mil_sample.csv`, keeping original row numbers.

- [ ] **Step 3: Write failing tests**

```python
# tests/test_models.py
def test_format_rows_groups_consecutive():
    assert format_rows([7102, 7103, 7104, 7110]) == "7102-7104;7110"
    assert format_rows([5]) == "5"

def test_requirement_rows_and_text():
    r = Requirement(req_id="X.1", title="T", lines=[Row(number=3, text="a"), Row(number=4, text="b")],
                    rationale=[Row(number=5, text="Rationale: c")])
    assert r.rows == [3, 4, 5] and r.text == "a b"

# tests/test_io_rows.py
def test_reads_utf8_bom(tmp_path):        # header "Row,Text", BOM → first row number int
def test_reads_cp1252(tmp_path):          # bytes "1,Caf\xe9 \x93quoted\x94" → text 'Café “quoted”'
def test_skips_blank_text_and_ignores_extra_columns(tmp_path):  # "1,,x\n2,abc,y" → [Row(2,"abc")]
def test_bad_row_number_names_line(tmp_path):  # "abc,text" on line 3 → ValueError matching "line 3"
def test_fixture_loads():                 # mil_sample.csv → first Row.number == 536
```

- [ ] **Step 4: Run** `pytest tests/test_models.py tests/test_io_rows.py -v` — Expected: FAIL (import errors).

- [ ] **Step 5: Implement** models and `read_rows`. `read_rows` tries `utf-8-sig`, falls back to `cp1252`; uses `csv.reader`; skips the header if its first cell is not an integer on line 1; takes the first two columns; strips text.

- [ ] **Step 6: Run** the same tests — Expected: PASS.

- [ ] **Step 7: Commit** `git add -A && git commit -m "feat: project setup, models, row CSV reader"`

---

### Task 2: Specification profiles

**Files:**
- Create: `reqtool/profile.py`, `profiles/generic.yaml`, `profiles/mil-std-11991c.yaml`
- Test: `tests/test_profile.py`

**Interfaces:**
- Produces:
  - `AreaRule(prefix: str, area: str)`
  - `Profile(name: str, mode: Literal["numbered","sentence"] = "numbered", id_regex: str = "", heading_regex: str = "", remove_regexes: list[str] = [], toc_regex: str = r"\.{4,}\s*\d+\s*$", rationale_regex: str = r"^Rationale:", include_prefixes: list[str] = [], exclude_prefixes: list[str] = [], area_rules: list[AreaRule] = [], requirement_words: list[str] = ["shall","must","will"], nonmandatory_words: list[str] = ["should","may"], patterns_file: str | None = None)`
  - `Profile.area_for(req_id: str) -> str` — longest matching prefix; prefix `p` matches when `req_id == p` or `req_id.startswith(p + ".")`; no match → `"Other"`
  - `Profile.in_scope(req_id: str) -> bool` — included (empty include list = all) and not excluded, same prefix rule
  - `Profile.patterns_path: Path | None` — `patterns_file` resolved relative to the profile file
  - `load_profile(path: Path) -> Profile` — validates every regex compiles (`id_regex` must have named group `id` and `rest`, optional `title`), raising `ValueError` naming the bad key

- [ ] **Step 1: Write failing tests**

```python
def test_area_longest_prefix():
    p = Profile(name="t", area_rules=[AreaRule(prefix="C", area="Other"),
                                      AreaRule(prefix="C.3", area="Prohibited materials")])
    assert p.area_for("C.3.4.11") == "Prohibited materials"
    assert p.area_for("C.30.1") == "Other"          # C.30 is not C.3
def test_scope_include_exclude():  # include ["4","5","A"], exclude ["A.1"] → "4.4.1" True, "A.1.2" False, "3.1" False
def test_load_mil_profile():       # load profiles/mil-std-11991c.yaml; area_for("C.2.3.3") == "Parts list"
def test_bad_regex_named(tmp_path):# id_regex "(" → ValueError containing "id_regex"
def test_id_regex_needs_groups(tmp_path):  # id_regex without (?P<id>) → ValueError
```

- [ ] **Step 2: Run** `pytest tests/test_profile.py -v` — Expected: FAIL.

- [ ] **Step 3: Implement** `reqtool/profile.py` and both YAML files.

`profiles/mil-std-11991c.yaml` values (validated against the file):
- `id_regex`: `^(?P<id>(?:\d+|[A-F])(?:\.\d+)+)\.?\s+(?P<title>[A-Z][^.]{0,120}?)\.\s*(?P<rest>.*)$` (tolerates `Alloy.Tin` with no space)
- `heading_regex`: `^(?:\d+|[A-F](?:\.\d+)?)(?:\.\d+)*\s+[A-Z][A-Z0-9 ,&/()-]+$` (e.g. `B.1 SCOPE`, `4 GENERAL REQUIREMENTS`)
- `remove_regexes`: `^Source: https://assist\.dla\.mil`, `^Check the source to verify`, `^\d{1,3}$`, `^MIL-STD-11991C$`, `^APPENDIX [A-F]$`
- `include_prefixes`: `["4","5","A","B","C","D","E","F"]`
- `area_rules`: `C.2`→Parts list, `C.3`→Prohibited materials, `4.2`,`4.3`→Material selection, `A`→Design requirements

`profiles/generic.yaml`: `id_regex` `^(?P<id>(?:[A-Z]{2,6}-\d+|(?:\d+|[A-Z])(?:\.\d+)+(?:\.[a-z])?))\.?\s+(?:(?P<title>[A-Z][^.]{0,80}?)\.\s+)?(?P<rest>.*)$`, no removals beyond the default TOC rule, no area rules.

- [ ] **Step 4: Run** tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -am "feat: specification profiles"` (add new files first).

---

### Task 3: Building the requirement list

**Files:**
- Create: `reqtool/build_requirements.py`
- Test: `tests/test_build_requirements.py`

**Interfaces:**
- Consumes: `Row`, `Requirement` (Task 1); `Profile` (Task 2); `get_nlp` (Task 5, sentence mode only — import inside the sentence-mode function so numbered mode needs no spaCy)
- Produces: `build_requirements(rows: list[Row], profile: Profile) -> list[Requirement]`

Numbered mode, in order:
1. Drop rows matching any `remove_regexes` or `toc_regex`.
2. A row matching `id_regex` starts a requirement (`title` = group or first 60 chars of `rest`; `rest`, if non-empty, is its first line, keeping the row number). A row matching `heading_regex` ends the current requirement and is not kept. Other rows append to the current requirement; once a row matches `rationale_regex`, it and following rows go to `rationale`.
3. Drop requirements with empty `lines` (title-only headings such as `C.2.2 Prohibited Microcircuits and Semiconductors.`) and those not `in_scope`.
4. Repeated IDs: second occurrence `-b`, third `-c`, in document order.
5. `area = profile.area_for(req_id)`.

Sentence mode: join kept rows with spaces while recording each row's character span; split with `get_nlp()`; every sentence containing a `requirement_words` token (case-insensitive, whole word) becomes `Requirement(req_id=f"S-{n:04d}", title=<first 60 chars>, lines=<rows overlapping the sentence span, text = the sentence for the first row and "" for the rest>)`.

- [ ] **Step 1: Write failing tests** (use `mil_sample.csv` + `load_profile("profiles/mil-std-11991c.yaml")`)

```python
def test_multi_row_requirement_keeps_rows():
    zinc = by_id(reqs, "C.3.4.11")
    assert zinc.title == "Zinc or Zinc Alloys"
    assert [r.number for r in zinc.lines] == [7102, 7103, 7104]
    assert zinc.rationale[0].number == 7105
def test_no_space_after_title_period():   # "C.3.4.1" title == "Lead-free Tin Alloy", text starts "Tin alloy coatings"
def test_footer_and_toc_removed():        # no requirement text contains "assist.dla.mil"; 536 in no requirement's rows
def test_row_numbers_never_renumbered():  # every row number in output exists in the fixture with identical text
def test_duplicate_ids_get_suffix():      # rows "C.2.5.5 A. x shall y" and "C.2.5.5 B. z" → ids ["C.2.5.5","C.2.5.5-b"]
def test_heading_ends_requirement():      # row "B.1 SCOPE" not appended to the previous requirement
def test_area_assigned():                 # C.3.4.11 → "Prohibited materials"; 4.4.1 → "Other"
def test_sentence_mode():                 # 3 rows, 2 sentences with "shall", 1 without → 2 requirements S-0001, S-0002 with correct row numbers
```

- [ ] **Step 2: Run** `pytest tests/test_build_requirements.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `build_requirements` as described.
- [ ] **Step 4: Run** tests — Expected: PASS. Then run on the full file and check the count is roughly 400–450: `python -c "from pathlib import Path; from reqtool.io_csv import read_rows; from reqtool.profile import load_profile; from reqtool.build_requirements import build_requirements; print(len(build_requirements(read_rows(Path('mil-std-11991.csv')), load_profile(Path('profiles/mil-std-11991c.yaml')))))"`
- [ ] **Step 5: Commit** `git commit -m "feat: segment rows into requirements"`

---

### Task 4: Vocabulary

**Files:**
- Create: `reqtool/vocabulary.py`
- Test: `tests/test_vocabulary.py`

**Interfaces:**
- Produces:
  - Pydantic models `Part(type, date_code_age_years, applied_stress, rated_stress)`, `Material(name, pct: dict[str, float])`, `Plating(metal, spec, supplementary_type, thickness_uin)`, `Assembly(category)`
  - `FIELDS: frozenset[str]` — dotted names derived from the models (`"part.type"`, `"material.pct"`, …) plus bare names `government_approval`
  - `FUNCTIONS: frozenset[str] = {"table"}`
  - `ELEMENT_ALIASES: dict[str, str] = {"pb": "lead", "sn": "tin", "zn": "zinc", "cd": "cadmium", "ag": "silver", "au": "gold"}`
  - `check_expression(expr: str) -> list[str]` — parses with `ast.parse(expr, mode="eval")`; returns error strings for syntax errors, unknown dotted/bare names, calls to functions not in `FUNCTIONS`; allows constants, comparisons, `and/or/not`, subscripts, lists

- [ ] **Step 1: Write failing tests**

```python
def test_known_fields_pass():   assert check_expression('material.pct["zinc"] > 20 and not government_approval') == []
def test_unknown_field():       assert "material.zinc" in check_expression("material.zinc > 1")[0]
def test_disallowed_call():     assert check_expression('__import__("os")')  # non-empty
def test_syntax_error():        assert check_expression("part.type ==")      # non-empty
def test_fields_from_models():  assert "plating.thickness_uin" in FIELDS
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: draft vocabulary and expression checker"`

---

### Task 5: spaCy loader and pattern library

**Files:**
- Create: `reqtool/nlp.py`, `reqtool/patterns.py`, `patterns/shared.yaml`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Consumes: `check_expression`, `ELEMENT_ALIASES` (Task 4)
- Produces:
  - `get_nlp() -> spacy.Language` — cached `spacy.load("en_core_web_sm", exclude=["ner"])`
  - `Pattern(id: str, kind: Literal["data","evidence"], role: Literal["primary","modifier"] = "primary", regex: str, requires_lemmas: list[str] = [], normalize: dict[str, Literal["lemma","lower","element"]] = {}, fields: dict[str, str])`
  - `load_patterns(*paths: Path) -> list[Pattern]` — concatenates files in the order given, keeps file order; rejects duplicate IDs and any `fields` value that fails `check_expression` after substituting every `{name}` with `x` (strings) — raise `ValueError` naming the pattern ID

Pattern YAML entry shape:
```yaml
- id: PROHIBIT_USE
  kind: data
  regex: '(?i)^use of (?P<item>[^.]+?)\.?$'
  normalize: {item: lemma}
  fields:
    applies_to: '["part", "material"]'
    fail_if: 'part.type == "{item}" or material.name == "{item}"'
```

`patterns/shared.yaml` starting set (regexes apply to one sentence; general wording, not one document's sentences):

| id | kind/role | matches | fields |
|---|---|---|---|
| `PROHIBIT_USE` | data | `^use of <item>` | as above |
| `PROHIBIT_ABOVE_PCT` | data | `(greater\|more) than <value>\s*% <element>` | `fail_if: material.pct["{element}"] > {value}` |
| `PROHIBIT_BELOW_PCT` | data | `less than <value>\s*%\s*<element>` | `fail_if: material.pct["{element}"] < {value}` |
| `MIN_THICKNESS` | data | `less than <value> micro ?inch(es)? of <metal>` | `fail_if: plating.metal == "{metal}" and plating.thickness_uin < {value}` |
| `AGE_LIMIT` | data | `date codes? (more\|older) than <value> years` | `fail_if: part.date_code_age_years > {value}` |
| `DERATE_FACTOR` | data, requires_lemmas [derate] | `multiplying the .+? by <factor>` (factor a number) | `fail_if: part.applied_stress > part.rated_stress * {factor}` |
| `DERATE_TABLE` | data, requires_lemmas [derate] | `<table>TABLE [A-Z]-[IVXLC\d]+` | `fail_if: part.applied_stress > part.rated_stress * table("{table}")` |
| `EVIDENCE_PROCEDURE` | evidence | `^documented procedures shall <what>` | `needs: "Documented procedure: {what}"`, `check: "manual"` |
| `GOV_APPROVAL` | data, modifier | `(without\|unless\|except\|if approved by) (a )?government` | `unless: government_approval` |

`DERATE_FACTOR` is listed before `DERATE_TABLE` so an explicit factor wins.

- [ ] **Step 1: Write failing tests**

```python
def test_shared_library_loads():   ids = [p.id for p in load_patterns(Path("patterns/shared.yaml"))]; assert ids[0] == "PROHIBIT_USE"
def test_profile_patterns_after_shared_order_kept(tmp_path):  # load_patterns(a, b) → a's ids then b's ids
def test_duplicate_id_rejected(tmp_path)
def test_bad_field_rejected(tmp_path):  # fields {fail_if: "part.colour == 1"} → ValueError naming the id
def test_get_nlp_lemma():  assert [t.lemma_ for t in get_nlp()("capacitors")] == ["capacitor"]
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: spaCy loader and shared pattern library"`

---

### Task 6: Translator

**Files:**
- Create: `reqtool/translate.py`
- Test: `tests/test_translate.py`

**Interfaces:**
- Consumes: `Requirement`, `Translation` (Task 1); `Pattern`, `load_patterns`, `get_nlp` (Task 5); `ELEMENT_ALIASES` (Task 4)
- Produces:
  - `class Translator(Protocol): def translate(self, req: Requirement) -> Translation: ...` — the slot for a later local model
  - `PatternTranslator(patterns: list[Pattern])` with `.translate(req) -> Translation`
  - `TYPE_FOR_KIND = {"data": "Data check", "evidence": "Evidence"}`; no match → `"Needs manual translation"`

Algorithm:
1. Sentences = `get_nlp()(req.text).sents` (rationale is never translated).
2. Primary: for each primary pattern in list order, for each sentence in order, first pattern whose regex matches (and whose `requires_lemmas` all appear among the requirement's token lemmas) wins. Stop.
3. Modifiers: every modifier pattern that matches any sentence, in list order, adds its fields (only if a primary matched).
4. Captures: apply `normalize` (`lemma` = space-joined token lemmas lowercased; `lower`; `element` = lowercase then `ELEMENT_ALIASES`), then escape `\` and `"` before substitution.
5. Code: `rule(` for data, `evidence(` for evidence, then `"<req_id>",` and one `  name = value` line per field joined by `,\n`, closing `)`. No match → `manual("<req_id>")`.
6. `translated_by` = primary id plus `+modifier` ids, or `"manual"`.

- [ ] **Step 1: Write failing tests** (requirements built from real fixture rows via Task 3)

```python
def test_prohibit_use_lemmatized():   # C.2.3.3 → type "Data check", 'part.type == "aluminum electrolytic capacitor"' in code
def test_zinc_threshold_with_gov_modifier():  # C.3.4.11 → translated_by "PROHIBIT_ABOVE_PCT+GOV_APPROVAL"; 'material.pct["zinc"] > 20' in code
def test_lead_alias():                # C.3.4.1 → 'material.pct["lead"] < 3' in code
def test_age_limit():                 # C.2.1.6 → "part.date_code_age_years > 5"
def test_evidence():                  # 4.4.1 → type "Evidence", code starts 'evidence("4.4.1",'
def test_unmatched_is_manual():       # Requirement text "The widget shall be blue." → code 'manual("X.1")', type "Needs manual translation"
def test_code_is_valid_python_and_fields_known():  # every translation on the fixture: ast.parse(code) ok; each kwarg value passes check_expression
def test_quotes_escaped():            # "Use of 12\" connectors." → ast.parse succeeds and the string value round-trips
def test_deterministic():             # translating the fixture twice gives identical lists
def test_rationale_not_translated():  # requirement whose only "Use of" text is in rationale → manual
```

- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: offline pattern translator"`

---

### Task 7: Coverage report

**Files:**
- Create: `reqtool/coverage.py`
- Test: `tests/test_coverage.py`

**Interfaces:**
- Consumes: `Requirement`, `Translation`
- Produces:
  - `coverage_table(reqs: list[Requirement], translations: list[Translation]) -> list[dict]` — one row per area (in Area-value order, areas with 0 requirements omitted) plus a final `"All"` row; keys `area, total, data_check, evidence, needs_manual, pct_translated` (`pct_translated` = (data_check+evidence)/total×100, one decimal)
  - `pattern_counts(translations) -> dict[str, int]` sorted by pattern id
  - `write_coverage_csv(path: Path, table: list[dict], counts: dict[str, int]) -> None` — table rows, a blank line, then `pattern,count` rows
  - `coverage_summary(table, counts) -> str` — the "All" line first, e.g. `All: 412 requirements, 58.3% translated (180 data check, 60 evidence, 172 need manual translation)`

- [ ] **Step 1: Write failing tests** — 4 requirements across 2 areas with known types → exact table rows and the "All" row; summary first line exact string. **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: coverage report"`

---

### Task 8: Review records and saved-CSV round trip

**Files:**
- Create: `reqtool/review.py`; Modify: `reqtool/io_csv.py`
- Test: `tests/test_review.py`

**Interfaces:**
- Consumes: `Requirement`, `Translation`, `ReviewRecord`, `REVIEW_COLUMNS`, `format_rows` (Task 1); `check_expression` (Task 4)
- Produces:
  - `to_review_records(reqs, translations) -> list[ReviewRecord]` — `source_text` = one line per row as `"<row>: <text>"` (lines then rationale); `type` and `translated_by` from the translation
  - `write_review_csv(path: Path, records: list[ReviewRecord]) -> None` — UTF-8 with BOM, header = `REVIEW_COLUMNS`
  - `read_review_csv(path: Path) -> list[ReviewRecord]` — raises `ValueError` if columns differ from `REVIEW_COLUMNS`
  - `check_review(records) -> list[str]` — `"<req_id>: <problem>"` for: code that fails `ast.parse`; any kwarg value failing `check_expression` (skip for `manual(...)`); status not in the four values; Reviewed/Approved without the matching name

- [ ] **Step 1: Write failing tests**

```python
def test_round_trip_multiline(tmp_path):   # code with newlines and quotes survives write → read unchanged
def test_source_text_has_row_numbers():    # C.3.4.11 record source_text starts "7102: C.3.4.11 Zinc"
def test_check_review_flags():             # Approved with empty approved_by; code "rule(" ; field "part.colour" → 3 messages, each starting with the req_id
def test_wrong_columns_rejected(tmp_path)
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: review records, saved CSV, review checks"`

---

### Task 9: Review page (layout B)

**Files:**
- Create: `reqtool/review_page.py`, `reqtool/templates/review.html`, `reqtool/templates/review.js`
- Test: `tests/test_review_page.py`, `tests/js/review.test.mjs`

**Interfaces:**
- Consumes: `ReviewRecord`, `REVIEW_COLUMNS`
- Produces: `render_review_page(records: list[ReviewRecord], spec_name: str) -> str`

`review.html` holds the layout and CSS; `review.js` is inlined into it by `render_review_page`, along with the records as JSON in `<script type="application/json" id="data">` (JSON with `</` written as `<\/`) and `spec_name` HTML-escaped. All text is inserted with `textContent` / `.value`, never `innerHTML`.

`review.js` pure functions (exported for Node with `if (typeof module !== "undefined") module.exports = {...}`):
- `csvParse(text: string) -> string[][]` (RFC 4180: quotes, doubled quotes, newlines in fields, optional BOM)
- `csvFormat(rows: string[][]) -> string` (BOM, CRLF, quote when needed)
- `statusError(rec) -> string | null` — `"Reviewed by is required"` / `"Approved by is required"`
- `codeLooksValid(code: string) -> boolean` — balanced `()[]{}` and closed `"` strings, honoring `\"` (the full check is `run.py --check-review`)
- `mergeLoaded(current: object[], loaded: object[]) -> {records: object[], unmatched: string[]}` — takes the editable fields (`categories, code, status, reviewed_by, reviewed_date, approved_by, approved_date, notes`, plus `area`) from loaded records with the same `req_id`; `unmatched` = loaded `req_id`s not in current

Page behavior (from the approved mockup B): table columns Req (id + title) · Rows · Area · Type · Translated by · Status · Reviewed by · Approved by; click a row to open source text (read-only, row numbers shown) beside an editable code box, with Reviewer notes, Reviewed date, Approved date, Applies to categories below; status select blocks Reviewed/Approved and shows the `statusError` message when the name is missing; entering a name fills today's date if empty; code box shows a warning when `codeLooksValid` is false; search box over id/title/source/code; filters Area/Type/Status/Translated by; counts by status at top; **Save** downloads `<spec>-requirements-review-YYYY-MM-DD.csv`; **Load** reads a CSV, applies `mergeLoaded`, shows `unmatched` ids in a notice; `beforeunload` warns when there are unsaved edits; every edit is backed up to `localStorage` key `reqreview:<spec>` and restored on open (with a notice).

- [ ] **Step 1: Write failing tests**

```js
// tests/js/review.test.mjs  (node --test)
test("csv round trip with quotes and newlines", ...)   // csvParse(csvFormat(rows)) deep-equals rows
test("statusError", ...)                               // {status:"Approved", approved_by:""} → "Approved by is required"
test("codeLooksValid", ...)                            // 'rule("a",\n  x = "q\\"")' true; 'rule("a"' false
test("mergeLoaded reports unmatched", ...)             // loaded ids ["A","Z"], current ["A","B"] → A's code taken, unmatched ["Z"]
```
```python
# tests/test_review_page.py
def test_no_external_resources():      # no 'src="http', 'href="http', '@import', 'url(http' in output
def test_script_tag_in_text_is_safe(): # record with source_text "</script><b>x</b>&" → output contains exactly one "</script>" per script block and the JSON parses back to the same text
def test_columns_embedded():           # REVIEW_COLUMNS appear in the embedded data in order
```

- [ ] **Step 2: Run** `node --test tests/js/ && pytest tests/test_review_page.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** the template, JS and renderer.
- [ ] **Step 4: Run** the same — Expected: PASS.
- [ ] **Step 5: Check in a browser:** render the fixture page to `out/sample.html`, open it, and confirm: click-to-open, Approved blocked without name, Save downloads a CSV, Load of that CSV restores edits, reload restores the browser backup, closing with unsaved edits warns.
- [ ] **Step 6: Commit** `git commit -m "feat: self-contained review page"`

---

### Task 10: Profile suggestion for a new specification

**Files:**
- Create: `reqtool/suggest.py`
- Test: `tests/test_suggest.py`

**Interfaces:**
- Consumes: `Row`, `Profile`
- Produces: `suggest_profile(rows: list[Row], name: str) -> str` — YAML text loadable by `load_profile`, with comments listing evidence

Detects: (a) numbering style — counts rows matching each candidate ID style (`dotted numeric`, `lettered appendix A.1`, `PREFIX-####`, `3.2.1.a`) and picks the most frequent, else `mode: sentence`; (b) lines repeated on ≥ 5 % of pages-worth of rows (exact text appearing ≥ 10 times, or digits-only lines) → `remove_regexes` (escaped literal, with `\d+` replacing digit runs); (c) TOC lines present → default `toc_regex` kept. Each choice is preceded by a `#` comment giving the count and an example row number.

- [ ] **Step 1: Write failing tests** — on `mil_sample.csv` the suggestion contains `^Source: https://assist\.dla\.mil` (or its digit-generalized form) and dotted numbering; on `acme_spec.csv` it picks `PREFIX-####`; on rows with no numbering it outputs `mode: sentence`; every output loads with `load_profile`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: suggest a starting profile"`

(Task 10 uses `tests/fixtures/acme_spec.csv`; create it here if Task 11 has not: ~30 rows, IDs `REQ-0001`…, wording such as "The supplier shall not use cadmium plating.", "Use of PVC insulation.", "Resistors shall be derated by multiplying the rated power by 0.5.", a repeated footer `ACME PROPRIETARY - Page N`, one requirement spanning 3 rows.)

---

### Task 11: Command line, end-to-end, offline and no-spec-text proofs

**Files:**
- Create: `run.py`, `tests/fixtures/acme.yaml`, `tests/test_end_to_end.py`, `tests/test_offline.py`, `tests/test_no_spec_text.py`

**Interfaces:**
- Consumes: everything above
- Produces CLI:
  - `python run.py SPEC.csv [--profile PROFILE.yaml] [--out DIR]` — default profile `profiles/generic.yaml`, default out `out/<spec>/` where `<spec>` = profile `name` (generic → CSV file stem). Writes `<spec>-requirements-review.html`, `<spec>-requirements-review-initial.csv`, `<spec>-coverage-report.csv`; prints `coverage_summary`. Patterns: the profile's own patterns come **first**, then `patterns/shared.yaml`, so customer-specific wording wins: `load_patterns(profile.patterns_path, Path("patterns/shared.yaml"))` when the profile has patterns, else `load_patterns(Path("patterns/shared.yaml"))`.
  - `python run.py SPEC.csv --suggest-profile` — prints `suggest_profile` output.
  - `python run.py --check-review SAVED.csv` — prints `check_review` messages; exit code 1 if any, else prints `OK` and exits 0.

- [ ] **Step 1: Write failing tests**

```python
def test_end_to_end_mil(tmp_path):     # run on mil_sample.csv with the mil profile → 3 files exist; review CSV loads; C.3.4.11 code contains 'material.pct["zinc"] > 20'
def test_end_to_end_acme(tmp_path):    # run on acme_spec.csv with acme.yaml, no code changes → REQ-0003 multi-row requirement keeps its 3 rows; cadmium/PVC translated; footer absent
def test_check_review_exit_codes(tmp_path)  # clean CSV → 0 "OK"; CSV with Approved but no name → 1
def test_no_network(monkeypatch, tmp_path): # patch socket.socket.connect and socket.create_connection to raise; full mil_sample run succeeds
def test_no_spec_text_in_code():       # read every file under reqtool/ and run.py; none contains "11991", "MIL-STD", "assist.dla"
```

- [ ] **Step 2:** FAIL. **Step 3:** Implement `run.py` (argparse; `main(argv) -> int`). **Step 4:** PASS, then `pytest -q && node --test tests/js/` all green.
- [ ] **Step 5: Real run:** `python run.py mil-std-11991.csv --profile profiles/mil-std-11991c.yaml` — Expected: about 400–450 requirements; record the printed coverage summary in the commit message.
- [ ] **Step 6: Commit** `git commit -m "feat: command line, end-to-end and offline tests"`

---

### Task 12: Offline install package

**Files:**
- Create: `scripts/build_wheels.sh`, `install_offline.sh`, `README.md`

- [ ] **Step 1:** `scripts/build_wheels.sh` (run on an internet-connected machine): `pip download -r requirements.txt -d wheels/ --only-binary=:all: --python-version 3.12 --platform manylinux2014_x86_64` and the same with `--platform win_amd64`; downloads the `en_core_web_sm` wheel matching the pinned version from the spaCy models release into `wheels/`.
- [ ] **Step 2:** `install_offline.sh`: creates `.venv`, runs `pip install --no-index --find-links wheels/ -r requirements.txt`, then `python -c "import spacy; spacy.load('en_core_web_sm')"` and `pytest -q`.
- [ ] **Step 3: Verify offline install:** run `scripts/build_wheels.sh`, then in a fresh copy of the folder without network (`unshare -rn bash install_offline.sh` on Linux) — Expected: install succeeds and tests pass.
- [ ] **Step 4:** `README.md`: what the tool does, offline install, the three commands, how to write a profile (pointing at `profiles/mil-std-11991c.yaml`), how to add a pattern (pointing at `patterns/shared.yaml`), the review workflow, and the rule that only data cleared for the machine's network goes in.
- [ ] **Step 5: Commit** `git commit -m "chore: offline install package and README"`
