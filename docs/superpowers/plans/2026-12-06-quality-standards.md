# Quality Standards in the Translator and Review Site — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Classify every requirement sentence by requirement strength from a fixed, versioned knowledge base (MIL-STD-961E/962D/967, DoDM 4120.24, MIL-STD-31000C, AS9100D, AS9103A), translate only mandatory text, and enforce AS9100 sign-off, AS9103 key characteristics and MIL-STD-31000C deliverable tags on the review site.

**Architecture:** A new `reqtool/knowledge.py` loads `standards/definitions.yaml` and classifies requirements deterministically (regex + spaCy only). `PatternTranslator` consumes that classification. The Django app stores the new fields, shows the strength table read from the same file, and enforces the sign-off rules in `reviews/services.py`.

**Tech Stack:** Python 3.12, spaCy 3.8 (`en_core_web_sm`), Pydantic 2, PyYAML, Django 5.2, SQLite, Bootstrap 5.3 (CDN), uv.

**Spec:** `docs/superpowers/specs/2026-12-06-quality-standards-design.md`

## Global Constraints

- Offline: no network calls from `reqtool/` or the Django app (Bootstrap CDN in the browser is the one exception).
- Deterministic: same text + same `definitions.yaml` version + same profile → same strength, type, code.
- No text of AS9100/AS9103 (SAE) is copied into the repo; help texts are the paraphrases already in `definitions.yaml`.
- Translated code is never passed to `eval`/`exec`.
- Strength names exactly: `Mandatory`, `Recommended`, `Permissive`, `Declarative`, `Capability`, `Descriptive`.
- Types exactly: `Data check`, `Evidence`, `Needs manual translation`, `Recommendation`, `Informational`.
- Statuses exactly: `Draft`, `Reviewed`, `Approved`, `Rejected`. Applicability exactly: `Applicable`, `Not applicable`.
- Independence message exactly: `Approved by must be a different person from Reviewed by (independent approval)`.
- Existing development data is discarded: delete `db.sqlite3` and re-upload; no data migration.
- Commit messages follow the repo hook (conventional subject ≤72 chars; What/Why/Who/Where; `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`), written to a message file and committed in a command of its own.
- Test commands: `uv run pytest -q` (repo root), `cd webapp && uv run python manage.py test reviews`, `node --test tests/js/*.test.mjs`.

## Review Focus

1. A Mandatory sentence that also contains "may", "will" or "can" ("…shall be cleaned of materials which may be detrimental…") → Mandatory, never weakened. (Task 1 fixture rows.)
2. Upper-case requirement words ("SHALL NOT") → same strength as lower case. (Task 1 test.)
3. Uploaded text containing `<script>` or `&` shown with strength highlighting → escaped, highlighting still applied. (Task 6 test.)
4. Bulk approval where the approver's name equals some items' Reviewed by (different case/spaces) → those items skipped and listed, the rest approved. (Task 5 test.)
5. A customer profile that moves "will" to Mandatory → "will" sentences translated, and "will" no longer Declarative. (Task 2 test.)

---

### Task 1: Knowledge base loader and sentence strength

**Files:**
- Create: `reqtool/knowledge.py`, `tests/test_knowledge.py`, `tests/fixtures/strength_11991c.csv`
- Modify: `standards/definitions.yaml` (version 6: add `heading_cues`)

**Interfaces:**
- Produces:
  - `DEFAULT_KB: Path` = `REPO_ROOT / "standards" / "definitions.yaml"`
  - `STRENGTH_RANK: list[str]` = `["Mandatory", "Recommended", "Permissive", "Declarative", "Capability", "Descriptive"]` (strongest first; used to pick a requirement's strength)
  - `class Knowledge(BaseModel)`: `version: int`, `sha256: str`, `raw: dict`, `strengths: list[StrengthDef]` (match order as in the file), `with_overrides(strength_words: dict[str, list[str]]) -> Knowledge`
  - `class StrengthDef(BaseModel)`: `name, meaning, phrases: list[str], words: list[str], source: str, translate: bool`
  - `load_knowledge(path: Path = DEFAULT_KB) -> Knowledge` (cached per path+mtime)
  - `sentence_strength(text: str, kb: Knowledge) -> str`
  - `strength_spans(text: str, kb: Knowledge) -> list[tuple[int, int, str]]` (character spans of matched words/phrases with their strength; for highlighting)

- [ ] **Step 1: Add heading cues to `standards/definitions.yaml`** (bump `version: 6`):

```yaml
# A requirement with no requirement word whose own title or nearest section heading
# names a prohibition is a mandatory prohibition (e.g. MIL-STD-11991C C.2.4
# "Prohibited General Parts" lists parts with no "shall"). Translator rule.
heading_cues:
  Mandatory: ["prohibited", "prohibition", "not permitted", "not allowed", "restricted parts", "restricted materials"]
```

- [ ] **Step 2: Write the fixture** `tests/fixtures/strength_11991c.csv` (columns `req_id,sentence,expected,note`) with exactly these rows, sentences copied from `mil-std-11991.csv` (public, Distribution A):

| req_id | sentence (start) | expected | note |
|---|---|---|---|
| 5.3.1.9.a | Die castings shall not be used where the casting might be subject to impact. | Mandatory | shall not |
| 5.2.17.8.e | Lead washers shall not be used. | Mandatory | |
| 5.3.2.2.1 | Foam plastics shall not be used for metal skin reinforcement… | Mandatory | |
| 5.4.3 | Brazed joints shall be designed for shear loading and shall not be used… | Mandatory | |
| 4.1.2 | System flow-down radiation hardness requirements* (low dose rate, high total dose) must be satisfied. | Mandatory | must |
| F.2.4 | Tailoring of the tests or inspections must be noted in the unauthorized supplier purchase report. | Mandatory | must |
| 5.4.4 | Exceptions must be approved by the procuring activity. | Mandatory | must |
| 5.4.2.1 | The joint areas of all parts to be welded shall be cleaned of contaminants and materials which may be detrimental… | Mandatory | may inside shall |
| 5.2.2.2 | The substrate material shall be such that it will not be the cause of… | Mandatory | will inside shall |
| 5.2.17.6.a | The design of the isolators shall be such that failure of the resilient material will not set… | Mandatory | will inside shall |
| 5.3.5 | Glare-proof glass shall be used when equipment to be viewed will be illuminated… | Mandatory | |
| 5.4.5.7 | Controlled coating thicknesses should be used for RF applications…, or the assembly shall be hermetically sealed. | Mandatory | should + shall |
| 5.2.7.1.c | The radiographic examination shall include the following accept and reject criteria: | Mandatory | lead-in |
| D.2.3 | Applicable contractor source control drawings shall be approved… and shall include the following as a minimum: | Mandatory | lead-in |
| B.2.3.1 | The evaluation shall use the appropriate method for verification such as test, inspection, demonstration, and/or analysis. | Mandatory | flag and/or |
| 5.2.7.1 | Fuses shall meet the requirements of SAE AS5372, MIL-PRF-15160 or MIL-PRF- 23419, as suitable for the application. | Mandatory | flag suitable |
| 4.4.4 | Documented procedures shall ensure that non- conforming materials and parts cannot be installed and/or fielded… | Mandatory | can inside shall |
| 5.2.1 | Suppliers of PWBs should meet the requirements of IPC-1791. | Recommended | |
| 5.4.4 | Neither primer nor sealant should be applied to the threaded portion of fasteners… | Recommended | |
| 5.4.1 | Structural bonding should conform to the guidelines of MIL-HDBK-83377. | Recommended | |
| 5.3.4 | Ceramic material not used for electrical purposes may be glazed or unglazed and need not be treated. | Permissive | |
| 5.3.8.6.e | Materials having moisture absorption of 1.0% or less… need not be impregnated. | Permissive | need not |
| D.2.4 | 2/ Radiation testing is not required for hardness non-critical (HNC) items (see D.2.5). | Permissive | not required |
| 5.2.17.8.h | When the assembly is not frequently disassembled… less thread engagement may be used. | Permissive | |
| 5.3.1.4.f | (1) Parts hardened up to 165 ksi UTS may be straightened at room temperature. | Permissive | |
| 4.3.5 | Parts and materials may be qualified by similarity when supporting data are available. | Permissive | |
| B.2.4.6 | The table contains a representation of the types of qualification test requirements that may apply. | Permissive | informational either way |
| B.2.4 | Generally, only the selected product will be qualified unless second sources are required or desired. | Declarative | |
| 4.2.1 | Handling of components can induce electrostatic discharge that can cause component damage. | Capability | |
| C.3.4.13 | In the presence of moisture and an electric field, silver migrates and can create short circuits very rapidly. | Capability | |
| A.3.2 | 8/ Aluminum electrolytic capacitors stored >1 year can result in increased DC leakage current. | Capability | |
| F.2.6 | The information contained herein is intended for compliance. | Descriptive | appendix statement |
| B.1.1 | This appendix is a mandatory part of this standard. | Descriptive | appendix statement |
| F.2.4 | Failing results are a strong indicator of a potential counterfeit part. | Descriptive | |
| 5.2.17.6.c | Deviations from this requirement are subject to the approval of the procuring activity. | Descriptive | KNOWN LIMITATION: binding without a requirement word; reaches the engineer as Informational |

Use the full sentence text from the CSV for each row (the "…" above only shortens this table).

- [ ] **Step 3: Write failing tests** in `tests/test_knowledge.py`:
  - `test_fixture_strengths`: every fixture row → `sentence_strength(sentence, kb) == expected`; on failure, list all mismatches.
  - `test_loads_version_and_fingerprint`: `kb.version == 6`; `kb.sha256 == hashlib.sha256(DEFAULT_KB.read_bytes()).hexdigest()`.
  - `test_upper_case_words`: `sentence_strength("Parts SHALL NOT be cadmium plated.", kb) == "Mandatory"`.
  - `test_whole_words_only`: `"The shallow cavity is mayonnaise-free."` → `Descriptive`.
  - `test_strength_spans`: for `"Lead shall not be used; zinc may be used."` the spans include `("shall not", "Mandatory")` and `("may", "Permissive")` by text slice.
  - `test_with_overrides_moves_word`: `kb.with_overrides({"Mandatory": ["shall", "must", "will"]})` → `"The contractor will provide drawings."` is `Mandatory`, and `"will"` is no longer in the Declarative words.
- [ ] **Step 4: Run** `uv run pytest tests/test_knowledge.py -q` — Expected: FAIL (`No module named reqtool.knowledge`).
- [ ] **Step 5: Implement `reqtool/knowledge.py`.** Matching: phrases before words; regex `\b…\b`, `re.I`; walk `kb.strengths` in file order, first hit wins. Because Mandatory is first in the file, any shall/must sentence stays Mandatory whatever else it contains. `with_overrides` replaces the listed strengths' `words` and removes those words from every other strength.
- [ ] **Step 6: Run** the same command — Expected: PASS. Then `uv run pytest -q` — Expected: all pass.
- [ ] **Step 7: Commit** (`feat: knowledge base loader and sentence strength`).

### Task 2: Requirement classification

**Files:**
- Modify: `reqtool/knowledge.py`, `reqtool/profile.py`, `profiles/mil-std-11991c.yaml`, `profiles/generic.yaml`
- Test: `tests/test_classify.py`

**Interfaces:**
- Consumes: Task 1 `Knowledge`, `sentence_strength`, `STRENGTH_RANK`.
- Produces:
  - `class Classification(BaseModel)`: `req_id: str`, `strength: str`, `sentences: list[tuple[str, str]]` (sentence, strength), `flags: list[str]`, `kc_suggestion: str` ("" if none), `deliverable: str`
  - `classify_all(reqs: list[Requirement], kb: Knowledge, document_kind: str, headings: dict[str, str] | None = None) -> list[Classification]` (`headings`: req_id prefix → heading title, from segmentation)
  - `Profile.document_kind: Literal["specification", "standard", "handbook"] = "specification"`; `Profile.strength_words: dict[str, list[str]] = {}`; old `requirement_words` still accepted: if a profile sets it, words not already Mandatory are moved to Mandatory via `strength_words`.
  - `Profile.knowledge(kb: Knowledge) -> Knowledge` returns `kb.with_overrides(self.strength_words)`.

Rules in `classify_all` (all from `definitions.yaml`):
- Requirement strength = strongest (by `STRENGTH_RANK`) of its sentence strengths.
- **Lead-in**: a sentence ending in a `lead_in.ends_with` cue passes its strength to following list items in the same requirement; a sub-item requirement (id ending `.a`, `-b`, `.1` …) whose parent requirement's text ends with a lead-in inherits the parent's strength when stronger.
- **Heading cue**: a Descriptive requirement whose title or nearest heading (from `headings`) contains a `heading_cues.Mandatory` cue → Mandatory, flag `"mandatory by heading: <heading>"`.
- **Imperative steps**: after a sentence containing an `imperative_procedures.lead_in_cues` cue, sentences whose first token is tagged `VB` by spaCy → Mandatory.
- **Section cap**: top-level section number (first id segment) in `sections[<kind>]` with `strength_cap` caps the strength; if the uncapped strength was Mandatory, flag `"'shall' in section N (<name>) is not allowed (MIL-STD-961E 4.6.6h / 962D 4.7.6h)"`. Appendix letters use their own appendix statement cues.
- **Handbook**: `document_kind == "handbook"` caps at Recommended.
- **Indefinite terms**: each `indefinite_terms.terms` term found in a Mandatory sentence adds flag `"ambiguous term: <term>"`.
- **KC suggestion** (Mandatory only): any `terms["Key characteristic"].cues` → `"names a key/critical characteristic"`; else a `numeric_cues` match next to a number → `"limit or tolerance on a feature: <match>"`.
- **Deliverable**: first deliverable whose cue occurs (file order, excluding Other); else `area_default_deliverable[area]`.

- [ ] **Step 1: Write failing tests** in `tests/test_classify.py` using `Requirement` objects built in the test:
  - `test_requirement_takes_strongest`: lines "May be painted. Shall be marked." → Mandatory.
  - `test_lead_in_items_inherit`: parent `5.2.7.1.c` text ends "shall include the following accept and reject criteria:", child `5.2.7.1.c.1` "Voids greater than 0.005 inch." → Mandatory.
  - `test_prohibited_heading_mandatory`: req `C.2.4.3` title "Crystals without adequate mounting support", `headings={"C.2.4": "Prohibited General Parts"}` → Mandatory with flag starting `"mandatory by heading"`.
  - `test_imperative_steps_mandatory`: "The following test shall be performed. Turn the indicator to zero. Apply 220 volts." → sentence strengths all Mandatory.
  - `test_section_6_shall_capped_and_flagged` (kind standard): req `6.2` "The contractor shall note this." → Descriptive with flag containing `"section 6"`.
  - `test_handbook_capped`: kind handbook, "The fastener shall be torqued." → Recommended.
  - `test_ambiguous_flag`: "Fuses shall be suitable for the application." → flags `["ambiguous term: suitable"]`.
  - `test_kc_suggested_not_on_permissive`: "Thickness shall be 0.10 ± 0.01 inch." → kc_suggestion starts `"limit or tolerance"`; "Thickness may be 0.10 ± 0.01 inch." → `""`.
  - `test_deliverable_from_cue_then_area`: "Parts shall be marked with the CAGE code." → `"Marking and identification"`; a Mandatory requirement with no cue in area "Parts list" → `"Parts list / associated lists"`.
  - `test_profile_will_mandatory` (Review Focus 5): profile with `strength_words: {Mandatory: [shall, must, will]}` → "The contractor will deliver the TDPL." → Mandatory.
  - `test_11991c_counts`: full `mil-std-11991.csv` with its profile → no requirement containing "shall"/"must" (outside capped sections) is below Mandatory; print counts per strength.
- [ ] **Step 2: Run** `uv run pytest tests/test_classify.py -q` — Expected: FAIL (`cannot import name 'classify_all'`).
- [ ] **Step 3: Implement** `Classification`, `classify_all`, profile fields; set `document_kind: standard` in `profiles/mil-std-11991c.yaml`; expose `Segmentation.headings` as `dict[str, str]` if it is not already (check `reqtool/build_requirements.py`).
- [ ] **Step 4: Run** the task's tests, then `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** (`feat: classify requirements by strength, headings, sections`).

### Task 3: Translator, review records, CLI checks

**Files:**
- Modify: `reqtool/translate.py`, `reqtool/models.py`, `reqtool/review.py`, `reqtool/io_csv.py` (if column handling needs it), `run.py`, `reqtool/build_requirements.py` (sentence mode uses Mandatory words from the knowledge base)
- Test: `tests/test_translate.py`, `tests/test_review.py`, `tests/test_run.py` (whichever exist), `tests/js/*.test.mjs` unchanged and green

**Interfaces:**
- Consumes: Task 2 `Classification`, `classify_all`, `Profile.knowledge`.
- Produces:
  - `PatternTranslator(patterns, kb: Knowledge)`; `translate(req: Requirement, cls: Classification) -> Translation`.
  - `Translation` gains `strength: str = ""`, `flags: list[str] = []`, `kc_suggestion: str = ""`, `deliverable: str = ""`.
  - `TYPES = ["Data check", "Evidence", "Needs manual translation", "Recommendation", "Informational"]`; `STATUSES = ["Draft", "Reviewed", "Approved", "Rejected"]`; `APPLICABILITY = ["Applicable", "Not applicable"]`.
  - `REVIEW_COLUMNS` = current 15 columns, then `document_type, strength, applicability, na_justification, key_characteristic, kc_note, kc_owner, deliverable, flags, kb_version` (same order).
  - `ReviewRecord` gains those fields (strings; `key_characteristic` "yes"/"no"; `applicability` default "Applicable").
  - `to_review_records(reqs, translations, document_type="Specification", kb_version=0)`.
  - `check_review` adds: `"Approved by must be a different person from Reviewed by (independent approval)"` when both set and equal (trimmed, case-insensitive); `"Not applicable needs a justification"`; blank code allowed only when type is Informational or applicability is Not applicable; a Recommendation with `manual(...)` code may not be Approved: `"a Recommendation must be adopted (rule or evidence code) or marked Not applicable before approval"`.

Translator behaviour:
- Strength not in {Mandatory, Recommended} → `Translation(type="Informational", translated_by=f"strength:{strength}", code="")`.
- Recommended → `type="Recommendation"`, `translated_by="strength:Recommended"`, code `manual("id")`.
- Mandatory → as today, but `+PARTIAL` counts only untranslated **Mandatory** sentences; each Recommended sentence inside adds one line `  # NOTE: recommended (should) sentence not translated; adopt or justify` without `+PARTIAL`.

- [ ] **Step 1: Write failing tests:**
  - `test_informational_blank_code`: Permissive requirement → type Informational, code "".
  - `test_recommendation_manual`: "Bonding should conform to MIL-HDBK-83377." → type Recommendation, code `manual("…")`.
  - `test_partial_counts_mandatory_only`: zinc requirement plus a "may" sentence → no `PARTIAL`; plus an untranslated shall sentence → `PARTIAL`.
  - `test_should_note_in_mandatory`: code contains the recommended NOTE line and still `ast.parse`s.
  - `test_check_review_independence`, `test_check_review_na_justification`, `test_check_review_recommendation_not_approved_manual`, `test_check_review_blank_code_informational_ok`.
  - `test_review_columns_appended`: first 15 columns unchanged; last is `kb_version`.
  - `test_run_end_to_end` (or extend the existing CLI test): `run.py mil-std-11991.csv --profile profiles/mil-std-11991c.yaml` output CSV passes `--check-review`, and the coverage report includes a per-strength count.
- [ ] **Step 2: Run** `uv run pytest -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement**; update `run.py` and the Django `import_spec` call sites to `classify_all` then `translate(req, cls)` (Django storage of the new fields is Task 4; here just keep `import_spec` working).
- [ ] **Step 4: Run** `uv run pytest -q`, `node --test tests/js/*.test.mjs`, `cd webapp && uv run python manage.py test reviews` — Expected: all pass (update existing tests that asserted the old statuses/types; ledger each as a Ruling).
- [ ] **Step 5: Commit** (`feat: translate by strength; AS9100 checks in check-review`).

### Task 4: Django data, upload and landing page

**Files:**
- Modify: `webapp/reviews/models.py`, new migration, `webapp/reviews/services.py` (`import_spec`, `spec_summary`), `webapp/reviews/forms.py` (`UploadForm`), `webapp/reviews/views.py` (`spec_list`, breadcrumbs context), templates `spec_list.html`, `upload.html`, `base.html` breadcrumb blocks in all templates
- Test: `webapp/reviews/tests/test_upload.py`, `test_spec_detail.py`, new `test_document_type.py`

**Interfaces:**
- Consumes: Task 3 translator and record fields; `load_knowledge`.
- Produces:
  - `Specification`: `document_type` (choices `Specification`, `Technical data package`), `kb_version: int`, `kb_sha256: str`.
  - `Requirement`: `strength`, `applicability` (default Applicable), `na_justification`, `key_characteristic: bool`, `kc_suggestion`, `kc_note`, `kc_owner`, `deliverable`, `flags` (TextField, one flag per line).
  - `import_spec(name, data, file_name, profile_name, document_type)`.
  - `spec_summary` adds `by_strength`, `kc_count`, `not_applicable`, `by_deliverable`, `flagged`, `kb_version`, `kb_sha256`.
  - `type_crumb(spec) -> tuple[str, str]` (label, landing anchor `#tdp` or `#spec`) used by every page's first breadcrumb after "Home".

- [ ] **Step 1: Write failing tests:** upload without document type → error "Choose the document type"; upload as Technical data package → landing page shows it under the "Technical data packages" heading and not under "Specifications"; spec page breadcrumb `Technical data packages › <name>`; imported requirement for the zinc row has strength Mandatory and `kb_version == 6`; summary `by_strength` sums to requirement count.
- [ ] **Step 2: Run** `cd webapp && uv run python manage.py test reviews` — Expected: FAIL.
- [ ] **Step 3: Implement**; `makemigrations`; README note: delete `db.sqlite3` and run `migrate`.
- [ ] **Step 4: Run** the Django suite — Expected: PASS.
- [ ] **Step 5: Commit** (`feat: document type, strength fields, grouped landing page`).

### Task 5: Sign-off rules, Not applicable, bulk approval

**Files:**
- Modify: `webapp/reviews/services.py` (`signoff_problems`, `save_code`), `views.py` (`requirement_not_applicable`, `requirement_signoff`, new `approve_informational`), `urls.py`, `forms.py` (`SignoffForm` KC fields), templates `requirement.html`, new `approve_informational.html`, `spec_detail.html` (button)
- Test: `webapp/reviews/tests/test_requirement.py`, `test_not_applicable.py`, new `test_bulk_approve.py`

**Interfaces:**
- Consumes: Task 4 fields; Task 3 messages (reuse the same strings).
- Produces:
  - `signoff_problems(req, status, reviewed_by, approved_by, key_characteristic=False, kc_note="", kc_owner="") -> list[str]` adds: independence message; `"Key characteristic needs a KC note and a KC owner"` when KC is ticked for Reviewed/Approved; Recommendation with `manual(...)` code may not be Approved (message from Task 3). Informational and Not applicable items need no tests.
  - Not applicable button: requires `reviewed_by` and `justification` (message `"Not saved: a justification is required to mark a requirement not applicable"`); sets applicability Not applicable, `na_justification`, code "", type Informational, status Reviewed, reviewed date today; redirects to the spec page.
  - `save_code` on a Not applicable item: applicability Applicable, status Draft, type `Needs manual translation`.
  - `approve_informational(request, pk)`: GET lists eligible items (type Informational, status Reviewed) and a name field; POST with `approved_by` approves each eligible item whose Reviewed by differs, sets date today, and reports approved count and the skipped ids. URL `specs/<int:pk>/approve-informational/`. Breadcrumbs: type crumb › spec › "Approve informational items".

- [ ] **Step 1: Write failing tests:** independence refused (incl. `" r. lee "` vs `"R. Lee"`); N/A without justification refused; N/A with justification → Reviewed + redirect to spec page + justification shown on requirement page; quality approves an N/A item; KC ticked without note/owner refused; Recommendation with manual code cannot be Approved; bulk approval (Review Focus 4): three Reviewed Informational items, one reviewed by "Q. Ann", approver "q. ann " → two Approved, one skipped and listed, a Draft Informational item and a Mandatory item untouched.
- [ ] **Step 2: Run** the Django suite — Expected: FAIL.
- [ ] **Step 3: Implement**; remove the `"Not applicable"` status choice from forms; existing Not-applicable tests updated to the new flow (Ruling).
- [ ] **Step 4: Run** the Django suite and `uv run pytest -q` — Expected: PASS.
- [ ] **Step 5: Commit** (`feat: independent approval, N/A justification, bulk approval`).

### Task 6: Strength table, highlighting, KC and deliverable on the pages, export

**Files:**
- Create: `webapp/reviews/templatetags/__init__.py`, `webapp/reviews/templatetags/strength.py`, template `_strength_table.html`
- Modify: `requirement.html`, `spec_detail.html`, `views.py` (`requirement`, `spec_detail` filters, `export_review`), `forms.py`
- Test: new `webapp/reviews/tests/test_strength_display.py`, `test_spec_detail.py`

**Interfaces:**
- Consumes: Task 1 `load_knowledge`, `strength_spans`; Task 4 fields.
- Produces:
  - Template filter `highlight_strength(text) -> SafeString`: escapes the text, then wraps each span from `strength_spans` in `<mark class="st-<name>">…</mark>`. Escaping happens on the pieces, never after wrapping.
  - `_strength_table.html`: rows read from `kb.strengths` (name, words + phrases, meaning, source). On the requirement page at the top (open); on the spec page collapsed.
  - Requirement page: each source line shows its strength badge; flags listed as warnings; KC block (suggestion text, tick box, KC note, KC owner, help text = `terms["Key characteristic"].meaning`); Feeds deliverable select (names from `deliverables`, shows its `tdp` element).
  - Spec page: summary tiles per strength, KC count, Not applicable count, flagged count, knowledge base `version` and first 12 chars of `sha256`; table columns Strength and KC; filters `strength=` and `kc=yes`.
  - `export_review` writes all `REVIEW_COLUMNS`.

- [ ] **Step 1: Write failing tests:** strength table on the requirement page contains every strength name and "MIL-STD-961E"; `highlight_strength('<script>x</script> shall & may')` contains `&lt;script&gt;`, `<mark class="st-Mandatory">shall</mark>`, `&amp;`, and no `<script>` (Review Focus 3); spec page filter `?strength=Recommended` lists only Recommendation rows; KC filter; exported CSV header equals `REVIEW_COLUMNS` and the file passes `check_review`.
- [ ] **Step 2: Run** the Django suite — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** (`feat: strength table, highlighting, KC and deliverable fields`).

### Task 7: Documentation and full-file check

**Files:**
- Modify: `README.md`, `profiles/mil-std-11991c.yaml` comments, `webapp/README.md`

- [ ] **Step 1:** README: knowledge base section (what `standards/definitions.yaml` is, how to change it and bump `version`, profile `strength_words` / `document_kind`), sign-off rules (independence, N/A justification, KC note/owner, bulk approval), "delete `db.sqlite3` and migrate" note.
- [ ] **Step 2:** End-to-end in a scratch `REVIEW_DB`: upload full `mil-std-11991.csv` as Specification with profile `mil-std-11991c`; record counts per strength and per type before (from `main`) and after; open the spec page, a Mandatory, a Recommendation and an Informational requirement page (200); mark one N/A with justification; bulk-approve Informational items with a different name; download review CSV; `uv run python run.py --check-review <csv>` → `OK`.
- [ ] **Step 3: Run** all three suites — Expected: PASS.
- [ ] **Step 4: Commit** (`docs: knowledge base and quality sign-off`).
