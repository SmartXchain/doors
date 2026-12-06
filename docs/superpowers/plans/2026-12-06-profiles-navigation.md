# Profiles, Revisions, Definitions Page and Navigation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Engineers create and revise customer profiles on the site (stored in the database, drawing-style revisions), every upload records profile revision + data version + definitions version, uploads can be re-translated with a newer revision carrying over unchanged decisions, plus a navbar, a read-only Definitions page and Django admin for people.

**Architecture:** `reqtool` gains loading a profile from YAML text (not only a file), shared validation, a revision-letter helper and a knowledge base built from bytes; it stays file-based for `run.py`. The Django app adds `Person`, `Profile`, `ProfileRevision` (insert-only) and `DefinitionsVersion` models, seeded lazily from the existing files on first use; uploads translate with the latest revision from the database. Profile pages are plain Django forms; the Changes window is a Bootstrap modal with a server-rendered diff (`difflib`).

**Tech Stack:** Python 3.12, Django 5.2, SQLite, Pydantic 2, PyYAML, `difflib` (stdlib), Bootstrap 5 (CDN, approved exception).

**Spec:** `docs/superpowers/specs/2026-12-06-profiles-navigation-design.md`

## Global Constraints

- Offline: no network calls from translator or site (CDN Bootstrap excepted).
- No standards text in code (`tests/test_no_spec_text.py`); citations live in YAML.
- Profiles and definitions live in the database; `profiles/*.yaml` and `standards/definitions.yaml` are seeds only. `run.py` keeps using files.
- Revision order: `-` (shown as "–"), then A … Z, AA, AB …; no letters skipped.
- Old revisions and existing uploads are never changed by a profile save or a re-translation.
- Profile name: lower-case letters, digits and dashes, unique, fixed after creation.
- Translation version text: `<profile> Rev <rev> · data <YYYY-MM-DD HH:MM> · definitions v<n>` (local time, `TIME_ZONE`).
- Review CSV appends `profile`, `profile_rev`, `data_version` after the current columns; older CSVs still pass `run.py --check-review`.
- People list empty → any typed name accepted. Otherwise: Reviewed by needs Engineer/Both, Approved by needs Quality/Both, profile Changed by needs Engineer/Both; message "not in the people list — add them in Admin".
- Existing uploads: none kept (delete `db.sqlite3`); no data migration.
- Tests: `uv run pytest -q`, `node --test tests/js/*.test.mjs`, `cd webapp && uv run python manage.py test reviews`.
- Commits: subject ≤72 chars; body What:/Why:/Who:/Where:; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; message written to a file, committed in a separate command.

## Review Focus

1. Two engineers edit the same profile from the same revision; the second save → refused ("Rev A was saved by … after you opened this page"), nothing overwritten. (Task 5 test.)
2. A setting containing `<script>` or `&` shown on detail page and in the Changes diff → escaped. (Task 4 test.)
3. Profile name `../x`, `My Profile`, `generic` (duplicate) → refused with a field error. (Task 5 test.)
4. Re-translating the same upload twice, or into a name that exists → second gets a unique name (`… (Rev B) 2`) or a field error on the confirm page; never an IntegrityError page. (Task 8 test.)
5. Carry-over when a requirement's tests exist: tests are copied with their code; evidence stays valid only because the carried code is identical; an item that goes to Draft keeps no tests. (Task 8 test.)

---

### Task 1: reqtool — profile from text, revision letters, knowledge from bytes, CSV columns

**Files:**
- Modify: `reqtool/profile.py`, `reqtool/knowledge.py`, `reqtool/models.py`, `reqtool/review.py`, `run.py`
- Test: `tests/test_profile_text.py` (new), `tests/test_knowledge.py`, `tests/test_review.py`, `tests/test_end_to_end.py`

**Interfaces:**
- Produces:
  - `reqtool.profile.profile_from_yaml(text: str, base_dir: Path) -> Profile` — raises `ValueError` with a message naming the key, for: YAML that is not a mapping, unknown keys (`extra="forbid"` on `Profile`), invalid regexes, missing named groups. `load_profile(path)` calls it.
  - `reqtool.profile.check_profile(profile: Profile, kb: Knowledge) -> list[str]` — all problems as messages `"<key>: <problem>"` (regex compile, groups, `strength_words` via `kb.with_overrides`); empty list = OK.
  - `Profile.revision: str = ""` (set in exported files; `run.py` uses it).
  - `reqtool.profile.next_revision(rev: str) -> str` — `"-"→"A"`, `"A"→"B"`, `"Z"→"AA"`, `"AZ"→"BA"`, `"ZZ"→"AAA"`.
  - `reqtool.knowledge.knowledge_from_bytes(data: bytes) -> Knowledge` (`_load` uses it).
  - `REVIEW_COLUMNS` + `["profile", "profile_rev", "data_version"]`; `ReviewRecord` fields of the same names, default `""`.
  - `to_review_records(..., profile: str = "", profile_rev: str = "", data_version: str = "")`.

- [ ] **Step 1: Write failing tests** in `tests/test_profile_text.py`:
  - `test_profile_from_yaml_matches_file`: `profile_from_yaml(Path("profiles/mil-std-11991c.yaml").read_text(), Path("profiles"))` equals `load_profile(...)` (compare `model_dump()`).
  - `test_unknown_key_rejected`: `"name: x\nid_regx: '^a'"` → `ValueError` matching `id_regx`.
  - `test_not_a_mapping_rejected`: `"- a\n- b"` → `ValueError`.
  - `test_check_profile_reports_all`: profile with `heading_regex: '('` and `strength_words: {Mandatory: [will]}` → two messages, one starting `heading_regex:`, one starting `strength_words:`.
  - `test_next_revision`: the five pairs above.
  - In `tests/test_knowledge.py`: `test_knowledge_from_bytes` — same `version` and `sha256` as `load_knowledge()` for the file's bytes.
  - In `tests/test_review.py`: `test_new_version_columns` — `REVIEW_COLUMNS[-3:] == ["profile", "profile_rev", "data_version"]`; a 25-column CSV (without them) still reads and checks clean.
  - In `tests/test_end_to_end.py`: run output review CSV has `profile_rev == ""` for the plain file and `"B"` when the profile YAML has `revision: B`; `data_version` matches `^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$`.
- [ ] **Step 2: Run** `uv run pytest -q` — Expected: the new tests FAIL (missing names).
- [ ] **Step 3: Implement.** `Profile.model_config = ConfigDict(extra="forbid")` (check the two seed files still load). Move the regex checks of `load_profile` into `check_profile` (raising variant used by `profile_from_yaml` raises the first problem). `run.py` passes `profile=profile.name, profile_rev=profile.revision, data_version=<now local, "%Y-%m-%d %H:%M">`. `read_review_csv` accepts 15, 25 or 28 columns.
- [ ] **Step 4: Run** `uv run pytest -q` and `node --test tests/js/*.test.mjs` — Expected: PASS.
- [ ] **Step 5: Commit** `feat: profiles from text, revision letters, version columns`.

### Task 2: Database models, seeding, uploads use the latest revision

**Files:**
- Modify: `webapp/reviews/models.py`, `webapp/reviews/services.py`, `webapp/reviews/forms.py`, `webapp/reviewsite/settings.py`
- Create: migration `0004_profiles_people_definitions`
- Test: `webapp/reviews/tests/test_profile_models.py` (new); update tests that patch `PROFILES_DIR`

**Interfaces:**
- Consumes: Task 1 `profile_from_yaml`, `check_profile`, `next_revision`, `knowledge_from_bytes`.
- Produces (models):
  - `Person(name unique, role in ["Engineer","Quality","Both"], active bool=True)`.
  - `Profile(name unique, created_at)`; `.latest -> ProfileRevision`; `.revisions` ordered by `created_at`.
  - `ProfileRevision(profile FK PROTECT, rev, settings_yaml, sha256, created_at auto, changed_by, reason)`, unique `(profile, rev)`; `save()` raises `ValueError("revisions cannot be changed")` when `pk` is set; `delete()` raises the same. `.settings() -> reqtool Profile` (via `profile_from_yaml(settings_yaml, REPO_ROOT/"profiles")`). `.label` = `"–"` for `"-"` else rev.
  - `DefinitionsVersion(version int, content bytes/text, sha256 unique, loaded_at auto, loaded_by)`; `.knowledge() -> Knowledge`.
  - `Specification` adds `profile_revision FK ProfileRevision PROTECT null`, `definitions FK DefinitionsVersion PROTECT null`, `retranslated_from FK self SET_NULL null related_name="retranslations"`; property `data_version -> str` (local `uploaded_at`, `"%Y-%m-%d %H:%M"`); property `translation_version -> str` (Global Constraints format). Keep `profile` CharField (name) and `kb_version`/`kb_sha256`.
  - `Requirement` adds `auto_type`, `auto_translated_by`, `auto_code` (what the translator produced; set at import, never edited) and `carry_note` (blank, or the reason it went to Draft on re-translate).
- Produces (services):
  - `ensure_seeded() -> None` — if no `Profile`: create one per `profiles/*.yaml` with revision `"-"`, changed_by `"initial import"`, reason `"Imported from profiles/<file>"`.
  - `current_definitions() -> DefinitionsVersion` — latest row; if the file's sha256 differs from it (or none), insert a new row (`loaded_by="definitions file"`) and return it.
  - `available_profiles() -> list[str]` from the database (generic first), calls `ensure_seeded()`.
  - `import_spec(name, data, file_name, profile_name, document_type="Specification") -> Specification` — uses `Profile.latest.settings()` and `current_definitions().knowledge()`; stores `profile_revision`, `definitions`, `auto_*`.
  - `spec_knowledge(spec)` uses `spec.profile_revision.settings().knowledge(spec.definitions.knowledge())`.
- Settings: add `django.contrib.admin`, `django.contrib.auth` (and the auth middleware + context processor) for Task 3.

- [ ] **Step 1: Write failing tests** (`test_profile_models.py`):
  - `test_seeded_on_first_use`: `available_profiles() == ["generic", "mil-std-11991c"]`; each has one revision `"-"`, `label == "–"`.
  - `test_revision_insert_only`: changing and saving an existing `ProfileRevision` raises `ValueError`; so does `delete()`.
  - `test_definitions_recorded_once`: two calls to `current_definitions()` → one row; version equals the file's.
  - `test_upload_records_versions`: after `import_spec(...)`, `spec.profile_revision.rev == "-"`, `spec.definitions.version == load_knowledge().version`, `spec.translation_version` matches `^mil-std-11991c Rev – · data \d{4}-\d{2}-\d{2} \d{2}:\d{2} · definitions v\d+$`; a requirement's `auto_code == code`.
  - `test_upload_uses_latest_revision`: add revision `"A"` whose `include_prefixes` is `['C']`; new upload contains only `C.*` requirements and records rev `"A"`.
  - Update `ProfileWordsTests` (Task 6 of the previous plan) to create a revision with `strength_words` instead of patching `PROFILES_DIR`.
- [ ] **Step 2: Run** web tests — Expected: new tests FAIL.
- [ ] **Step 3: Implement** models, migration, services. Delete `PROFILES_DIR` file lookups from `import_spec`/`spec_knowledge` (keep the constant for seeding).
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: profiles and definitions in the database`.

### Task 3: Navbar, Home, Specifications / Data packages, Definitions, Admin and people

**Files:**
- Modify: `webapp/reviews/templates/reviews/base.html`, `views.py`, `urls.py`, `webapp/reviewsite/urls.py`, `spec_list.html` → split, `upload.html`, breadcrumbs in all templates
- Create: `home.html`, `upload_list.html` (one template for both types), `definitions.html`, `webapp/reviews/admin.py`
- Test: `webapp/reviews/tests/test_navigation.py` (new); update landing/breadcrumb tests

**Interfaces:**
- URLs: `/` `home`; `/specifications/` `spec_list` (type Specification); `/data-packages/` `tdp_list`; `/definitions/` `definitions`; `/profiles/` `profile_list` (Task 4; navbar links to it now with a placeholder view that Task 4 replaces); `/admin/` Django admin; `/upload/?type=tdp` preselects Technical data package.
- `Specification.type_label` → "Specifications" / "Data packages"; `type_url_name` → `"spec_list"` / `"tdp_list"` (replaces `type_anchor`).
- Admin registers `Person` (list_display name, role, active; list_filter role, active). `Profile`, `ProfileRevision`, `DefinitionsVersion` registered read-only (no add/change/delete permissions).

- [ ] **Step 1: Write failing tests:**
  - `test_navbar_on_every_page`: home, both lists, definitions, upload, a spec page and a requirement page each contain links `href="/"`, `"/profiles/"`, `"/specifications/"`, `"/data-packages/"`, `"/definitions/"`, `"/admin/"`, and the current one has `aria-current="page"`.
  - `test_lists_split_by_type`: a TDP upload appears on `/data-packages/` not `/specifications/`, and vice versa; each list has an `Upload file` link with the right `?type=`.
  - `test_upload_preselects_type`: `GET /upload/?type=tdp` → `<option value="Technical data package" selected>`.
  - `test_home_overview`: shows counts of specifications and data packages and of Draft and Reviewed items; links to the two most recent uploads.
  - `test_definitions_page`: shows `Definitions version <n>`, the strength table, "Key characteristic" with its meaning and source, the deliverables; a definitions entry containing `<b>` (insert a `DefinitionsVersion` with such content) appears escaped.
  - `test_admin_people`: a superuser logged in via `self.client.force_login` can add a `Person` at `/admin/reviews/person/add/`; anonymous `GET /admin/` redirects to the admin login; `/admin/reviews/profilerevision/<id>/change/` POST does not change it.
  - Breadcrumbs: spec page → `Home › Specifications › name`; TDP → `Home › Data packages › name`.
- [ ] **Step 2: Run** web tests — Expected: new tests FAIL.
- [ ] **Step 3: Implement.** Bootstrap `navbar-expand-lg`; active item from a `nav` context variable each view sets. Definitions page renders `current_definitions().knowledge().raw` with Django escaping, sections in the design's order, unknown top-level keys shown as a generic key/value section.
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: navbar, home, type lists, definitions page, admin`.

### Task 4: Profile list, detail, Changes window, export

**Files:**
- Create: `profile_list.html`, `profile_detail.html`, `_profile_changes_modal.html`, `webapp/reviews/profiles.py` (profile view helpers)
- Modify: `views.py`, `urls.py`
- Test: `webapp/reviews/tests/test_profile_pages.py` (new)

**Interfaces:**
- URLs: `/profiles/` `profile_list`; `/profiles/<name>/` `profile_detail` (latest); `/profiles/<name>/rev/<rev>/` `profile_revision` (read-only old revision; `-` in URL as `-`); `/profiles/<name>/rev/<rev>/export.yaml` `profile_export`.
- `reviews.profiles.SECTIONS: list[tuple[str, list[tuple[key, label, help, example]]]]` — the design's sections; help texts taken from the seed file comments.
- `reviews.profiles.revision_diffs(profile) -> list[dict(rev, label, created_at, changed_by, reason, lines: list[tuple[kind, text]])]` with kind in `"add"`, `"remove"`, `"same"`, from `difflib.unified_diff` of the YAML of consecutive revisions; first revision lists all lines as `"add"`.
- Export: `settings_yaml` with a first comment line `# <name> Rev <label> — exported <date>` and `revision: <rev>` set, content type `text/yaml`, filename `<name>-rev-<rev>.yaml`.

- [ ] **Step 1: Write failing tests:**
  - `test_list_columns`: each profile row shows name, document kind, mode, `Rev –`, date, changed by, uploads count, a `Changes` button targeting `#changes-<name>`; a `New profile` link to `/profiles/new/`.
  - `test_changes_modal_diff`: after adding revision A that changes `include_prefixes`, the list page's modal for that profile shows `Rev A`, its reason and changed-by, a removed line and an added line for `include_prefixes`.
  - `test_detail_sections`: detail page shows every section heading and each setting's value; `Edit` link; revision history with links to each revision; uploads per revision.
  - `test_old_revision_read_only`: `/profiles/<name>/rev/-/` shows Rev – values and no Edit/Save form.
  - `test_setting_escaped`: a revision with `heading_regex: '<script>x</script>'` → `&lt;script&gt;` on detail and in the modal, never `<script>x`.
  - `test_export_round_trip`: exported text → `profile_from_yaml` gives the same settings and `revision == "A"`.
  - `test_unknown_profile_404`.
- [ ] **Step 2: Run** — Expected: FAIL. 
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: profile list, detail, changes window, export`.

### Task 5: Create and edit profiles (new revision on save)

**Files:**
- Create: `webapp/reviews/profile_forms.py`, `profile_form.html`
- Modify: `views.py`, `urls.py`, `services.py`
- Test: `webapp/reviews/tests/test_profile_edit.py` (new)

**Interfaces:**
- URLs: `/profiles/new/` `profile_new`; `/profiles/<name>/edit/` `profile_edit`; `/profiles/<name>/save-as/` `profile_save_as` (form prefilled from latest, name empty).
- `ProfileForm` fields: `name` (create/save-as only), `document_kind`, `mode`, `id_regex`, `subitem_regex`, `heading_regex`, `remove_regexes` (textarea, one per line), `toc_regex`, `rationale_regex`, `include_prefixes`, `exclude_prefixes` (one per line), `area_rules` (textarea `prefix: area` per line, area in `AREAS`), `strength_words` (textarea `Strength: w1, w2` per line), `patterns_file` (choice: blank + files in `profiles/` and `patterns/` other than `shared.yaml`), `changed_by`, `reason` (required), hidden `base_rev` (edit only).
  - `ProfileForm.to_yaml() -> str` (stable key order as in `Profile.model_fields`, omits defaults equal to `Profile()` defaults except `name`).
  - `ProfileForm.initial_from(profile: reqtool Profile) -> dict`.
- `services.save_profile_revision(profile_name: str | None, form_data, base_rev: str | None) -> ProfileRevision` raises `ProfileConflict` when `base_rev != latest.rev`, `NoChanges` when sha256 equals latest.
- Validation (field errors; nothing saved): name regex `^[a-z0-9]+(?:-[a-z0-9]+)*$`, unique; every `check_profile` message attached to its field; `changed_by` people rule (Global Constraints); reason non-blank.

- [ ] **Step 1: Write failing tests:**
  - `test_new_starts_from_generic`: `GET /profiles/new/` — `id_regex` box contains generic's `id_regex`; name empty.
  - `test_create_profile`: POST valid → `Profile` "acme-spec" with revision `"-"`, redirect to its detail; message "Saved acme-spec Rev –".
  - `test_edit_makes_new_revision`: edit generic with `base_rev="-"` changing `include_prefixes` → revision `"A"`; Rev – unchanged (same sha256, same settings_yaml).
  - `test_bad_name_refused`: `"../x"`, `"My Profile"`, `"generic"` → field error on name, no new Profile.
  - `test_bad_regex_refused`: `heading_regex="("` → error under Headings; `id_regex` without `(?P<id>` → error naming `id`.
  - `test_strength_words_refused`: `"Mandatory: will"` → error mentioning shall.
  - `test_reason_required`, `test_no_changes_refused`.
  - `test_conflict_refused`: two edits from `base_rev="-"`; the second → message containing "Rev A was saved by", no revision B.
  - `test_people_rule_on_changed_by`: with a `Person("Q. Ann", "Quality")` only, `changed_by="Q. Ann"` → error; `"Unknown"` → "not in the people list — add them in Admin"; with no people, any name OK.
  - `test_save_as_new_profile`: save-as from mil-std-11991c with name "mil-std-11991d" → new profile at Rev – with the same settings except name.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.** Form grouped by `SECTIONS` (Task 4) with help and example under each box.
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: create and edit profiles with revisions`.

### Task 6: Suggest from a sample file, try on a sample file

**Files:**
- Modify: `profile_forms.py`, `views.py`, `profile_form.html`, `services.py`
- Test: `webapp/reviews/tests/test_profile_sample.py` (new)

**Interfaces:**
- Both are extra submit buttons on the create/edit form with a file input `sample` (same CSV reading as upload: `read_upload`).
- `services.suggest_settings(rows: list[Row], name: str) -> dict` — `yaml.safe_load(suggest_profile(rows, name))` merged over the form's current values (only keys the suggestion sets).
- `services.try_profile(profile: reqtool Profile, rows) -> dict(requirements: int, first: list[(id, title)][:20], unassigned: int, headings: int, by_strength: dict, mode_used: str)` using the current definitions.
- Neither saves anything; both re-render the form with the posted values (and, for suggest, the filled boxes plus a notice "Suggested from <file>; check every box").

- [ ] **Step 1: Write failing tests:**
  - `test_suggest_fills_boxes`: post `mil_sample.csv` with `action=suggest` → response form has `mode` numbered and an `id_regex` containing `(?P<id>`; no new `ProfileRevision`.
  - `test_try_shows_results`: post mil-std-11991c settings with `action=try` and the sample → page shows "Requirements found", `C.3.4.11`, unassigned count, strength counts; nothing saved.
  - `test_try_with_bad_regex`: shows the field error, no traceback.
  - `test_sample_bad_file`: a `.txt` → "The file must be a .csv file" beside the sample box.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: suggest and try profile settings on a sample`.

### Task 7: Version stamps on pages and export; people rule on sign-off

**Files:**
- Modify: `views.py` (`export_review`), `services.py` (`signoff_problems`, `approve_informational`), `spec_detail.html`, `requirement.html`, `approve_informational.html`, `forms.py` (datalist of people)
- Test: `webapp/reviews/tests/test_versions.py` (new), `test_requirement.py`, `test_bulk_approve.py`

**Interfaces:**
- Consumes: `Specification.translation_version`, `Person`.
- `services.people_problem(name: str, roles: set[str]) -> str | None` — `None` when the people list is empty or the active person has one of `roles`; otherwise the message from Global Constraints (role mismatch: "<name> is not an Engineer" / "not Quality").
- Sign-off: Reviewed by → `{"Engineer","Both"}`; Approved by and bulk approval → `{"Quality","Both"}`. Name boxes use `<datalist>` of active people.

- [ ] **Step 1: Write failing tests:**
  - `test_translation_version_shown`: spec page, requirement page and bulk page contain `spec.translation_version`.
  - `test_export_version_columns`: export has `profile`, `profile_rev` (`-`), `data_version` equal to `spec.data_version`; `run.py --check-review` on it → OK (call `check_review(read_review_csv(...)) == []`).
  - `test_signoff_people_rule`: with people R. Lee (Engineer) and Q. Ann (Quality): Reviewed by "Q. Ann" refused; Approved by "R. Lee" refused; "Nobody" refused with the Admin message; with no people the old tests still pass.
  - `test_bulk_people_rule`: bulk Approved by an Engineer → nothing approved, message shown.
  - `test_datalist`: requirement page lists active people's names in a `<datalist>`; inactive ones not.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: version stamps and people list on sign-off`.

### Task 8: Re-translate with a newer revision, carrying over unchanged items

**Files:**
- Modify: `services.py`, `views.py`, `urls.py`, `spec_detail.html`, `requirement.html`
- Create: `retranslate_confirm.html`
- Test: `webapp/reviews/tests/test_retranslate.py` (new)

**Interfaces:**
- URL: `/specs/<pk>/retranslate/` `retranslate` (GET confirm page with name box, POST does it).
- `services.retranslate(spec, new_name: str) -> Specification`:
  - New `Specification` from the stored `SourceRow`s, latest profile revision, `current_definitions()`, same `document_type`, `retranslated_from=spec`.
  - For each new requirement, old one with same `req_id`: **carry** when old `source_text` == new `source_text` and old (`auto_type`, `auto_translated_by`, `auto_code`) == new — copy `code, type, translated_by, status, reviewed_by/date, approved_by/date, applicability, na_justification, key_characteristic, kc_note, kc_owner, deliverable, notes, categories` (area comes from the new revision) and copy its `TestCase` rows (same fields, same `code_hash`). Otherwise Draft with `carry_note` = "text changed" / "translation changed" / "new requirement".
  - Returns the new spec. Old spec and its rows untouched (no `save()` on old objects).
- `services.removed_requirements(new_spec) -> list[str]` — ids in `retranslated_from` not in the new spec.
- `services.default_retranslate_name(spec) -> str` — `"<name> (Rev <label>)"`, adding ` 2`, ` 3` … while taken.
- Spec page: when `spec.profile_revision != Profile.latest`, a "Re-translate with Rev X" button; "Re-translated from <link>" / "Superseded by <link>" notes; carry counts ("412 carried over, 34 need review"), removed ids. Requirement page: when `carry_note`, an alert with the reason and the old requirement's code, status and names (link to the old requirement).

- [ ] **Step 1: Write failing tests:**
  - `test_button_only_when_newer_revision`.
  - `test_carry_over_unchanged`: approve/N-A/KC some items and add tests on a translated one; add a revision that only changes an `area_rules` entry for `C.2` (translation unchanged); retranslate → those items keep status, names, justification, KC, tests (same count, `code_hash`), and take `area` from the new revision; new spec's `profile_revision.rev == "A"`.
  - `test_changed_goes_to_draft`: revision that changes `strength_words` so a "will" item becomes Mandatory → that item Draft with `carry_note == "translation changed"`, other items carried.
  - `test_old_spec_untouched`: snapshot old spec's requirements (all field values) and tests before; identical after.
  - `test_removed_listed`: revision excluding `C.4` → C.4 ids listed as removed on the new spec page.
  - `test_name_collision`: retranslate twice → second default name ends with ` 2`; confirm POST with an existing name → field error, no exception.
  - `test_links`: new page says "Re-translated from", old says "Superseded by".
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** in one `transaction.atomic()`.
- [ ] **Step 4: Run** all three suites — Expected: PASS.
- [ ] **Step 5: Commit** `feat: re-translate uploads with a newer profile revision`.

### Task 9: Documentation and end-to-end check

**Files:**
- Modify: `README.md`, `webapp/README.md`, `profiles/*.yaml` header comment (seeds only)

- [ ] **Step 1:** README: navbar pages; profiles on the site (create, edit, revisions – A B …, Changes window, save-as, suggest/try, export for `run.py`); definitions and profiles live in the database, seeded from files on first use; version stamps; re-translate and carry-over rules; Admin (`createsuperuser`, people and roles, people-list rules); delete `db.sqlite3` and migrate.
- [ ] **Step 2:** End-to-end on a scratch `REVIEW_DB`: migrate; create a superuser and two people in admin; create a profile from a sample (suggest, try, save); upload `mil-std-11991.csv` with mil-std-11991c; review and approve a few items; edit the profile (new revision); re-translate; check carried and Draft counts; export review CSV; `uv run python run.py --check-review <csv>` → OK; exported profile YAML used with `run.py --profile` → runs and stamps its revision.
- [ ] **Step 3: Run** all three suites — Expected: PASS.
- [ ] **Step 4: Commit** `docs: profiles, revisions, definitions and navigation`.
