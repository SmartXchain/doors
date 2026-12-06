# Offline Requirements Translator and Review Page — Design

Date: 2026-12-06
Status: Draft, awaiting approval
Source used for development: MIL-STD-11991C (Distribution Statement A, public release)

## Intent and the why

Engineers review part and assembly drawings against customer requirements such
as MIL-STD-11991C. They tell the designer what must be called out on the
drawing and check that the design meets the requirements. The long-term goal
is a tool that runs approved requirements, written as code, against drawing
data (parts list, material selection, prohibited materials, design
requirements) and produces a CSV of adjustments for the designer.

**The work is ITAR. The tool must run entirely on a local machine, with no
network connection, and nothing may leave the building or network.** The core
of this project is therefore an **offline translator** that turns requirement
text into code, plus a review page where an engineer checks every translation
for accuracy before it is ever applied to a part or assembly.

Customers provide requirements as two columns: row number and text.
**Each customer's specification is different** (numbering, headings, page
headers, wording). MIL-STD-11991C is only the example used to develop and test
the tool; nothing specific to it may be hard-coded. `mil-std-11991.csv` (8,280
rows, one PDF line per row) is the example input. One requirement often spans
several rows, and every result must point back to its rows.

## Specification profiles (how one tool handles many customers)

Everything that differs between specifications lives in a **profile**: a
plain, editable file per specification (`profiles/<name>.yaml`). The program
code holds no specification-specific text.

A profile sets:
- **Requirement start:** the pattern for section numbers/IDs (e.g. `4.4.1`,
  `C.3.4.11`, `REQ-0012`, `3.2.1.a`), or "sentence mode" for specifications
  without numbering, where each "shall"/"shall not"/"must" sentence becomes a
  requirement.
- **Rows to remove:** page headers, footers, table-of-contents lines.
- **Scope:** which sections to include or skip.
- **Area map:** which sections go to Parts list, Material selection,
  Prohibited materials, Design requirements, Other.
- **Extra patterns** for that customer's wording, added on top of the shared
  pattern library.
- **Requirement words** (e.g. shall, must, will; "should"/"may" treated as
  non-mandatory) if a customer uses different conventions.

Patterns are in two layers: a **shared library** that works on common
requirement language ("Use of …", "shall not exceed …", "greater than N %",
"Documented procedures shall …") and **profile patterns** for one customer.
The vocabulary (`vocabulary.py`) is shared across all customers, since it
describes parts, materials and assemblies, not a specification.

`python run.py <spec>.csv --profile profiles/<name>.yaml`. If no profile is
given, a generic profile is used (common numbering styles, sentence mode as
fallback), and `python run.py <spec>.csv --suggest-profile` prints the
numbering, repeated header/footer lines and table-of-contents lines it detects,
as a starting profile for the engineer to edit.

`profiles/mil-std-11991c.yaml` is delivered as the worked example.

## Goals

1. Turn a row/text CSV into whole requirements, each keeping every source row.
2. Translate each requirement into code **offline**, with a fixed pattern
   library plus spaCy, giving the same output every time for the same input.
3. Say clearly when a requirement could not be translated, rather than guess.
4. Give the engineer an editable HTML page (table layout, "option B") to review
   each requirement and its code, with **Reviewed by** and **Approved by**.
5. Save the review by downloading a CSV, and load it again to continue.
6. Report how much the patterns covered, so the team can judge whether a local
   language model is needed later.

## Non-goals (for now)

- Checking drawings or assemblies against the rules (the next project).
- A local language model. Planned as a possible later step (Google's
  downloadable **Gemma** models; Gemini itself is cloud-only), only if pattern
  results prove insufficient. This design leaves a slot for it.
- Django, PostgreSQL, user accounts, multi-user editing. Later; the saved CSV
  must import into PostgreSQL easily.
- Excel output. CSV only.

## Anti-goals (failure even if it works)

- **Any network access at run time.** No web calls, no telemetry, no model
  downloads, no fonts or scripts loaded from the internet in the HTML page.
- A translation that looks finished but is a guess. Unmatched requirements are
  marked "Needs manual translation", never filled with a weak match.
- Different output for the same input on a different run or machine.
- Losing the link between a requirement and its source rows.
- An Approved status without a name in Approved by.
- Losing a reviewer's work (closing the tab without saving must warn them).
- Changing the original requirement text. It is read-only.

## Constraints

- Python 3 in a project virtual environment (`.venv`).
- Libraries: spaCy with the `en_core_web_sm` model, Pydantic, pypdf (already
  present). **spaCy over NLTK** (builder's call): spaCy's sentence parsing
  shows which words are the subject, the limit and the value, which the
  patterns need; NLTK has no comparable built-in parser.
- **Offline install:** a `wheels/` folder with every package and the spaCy
  model as files, plus `install_offline.sh` that installs only from that
  folder (`pip install --no-index --find-links wheels/`). The folder is
  prepared once on a machine with internet access and carried in per your
  site's transfer procedure.
- The tool never opens a network connection; a test runs the translator with
  networking blocked to prove it.
- The HTML page is one self-contained file, works opened from disk in a
  modern browser, with no external resources.
- Development and tests in this session use only the public MIL-STD-11991C.
  Real ITAR requirements and drawing data are used only inside the building.

## Part 1 — Building the requirement list

`build_requirements.py` reads a row/text CSV and writes the requirement list,
following the profile. The rules below are what the **MIL-STD-11991C example
profile** sets; other profiles set their own.

**Segmentation.** A requirement starts at a line beginning with a section
number and title: `4.4.1 Procurement.`, `C.3.4.11 Zinc or Zinc Alloys.`,
`A.3.13 Resistors.` Following rows belong to it until the next section number.

**Rows removed before segmenting** (row numbers are never renumbered):
- Page footer: `Source: https://assist.dla.mil -- Downloaded: …` and
  `Check the source to verify that this is the current version before use.`
- Page headers and bare page numbers.
- Table-of-contents lines (dot leaders `......` then a page number).

**Scope.** Section 4 onward and Appendices A–F (about 420 numbered
requirements). Sections 1–3 (scope, publications, definitions) are skipped.

**Area tag** (reviewer can change): Parts list, Material selection,
Prohibited materials, Design requirements, Other. Starting map:

| Source | Area |
|---|---|
| C.2 Prohibited Parts | Parts list |
| C.3 Prohibited Materials | Prohibited materials |
| 4.2, 4.3 (selection, life cycle stresses) and material items | Material selection |
| Appendix A (derating) and design items | Design requirements |
| Everything else | Other |

**Rationale paragraphs** stay attached to their requirement, shown set apart,
and are not translated.

## Part 2 — Offline translator

`translate.py` turns each requirement into code using a pattern library.

**Pattern library** (`patterns/` folder for the shared library, plus each
profile's own patterns; plain files an engineer can read and extend). Each
pattern has an ID, the sentence shapes it matches (spaCy
`Matcher`/`DependencyMatcher` rules plus regex for numbers and units), and a
code template. Patterns are written to match general requirement language, not
one document's exact sentences. Starting set, shown with example wording from
MIL-STD-11991C:

| Pattern | Example wording | Produces |
|---|---|---|
| `PROHIBIT_USE` | "Use of aluminum electrolytic capacitors." | `prohibit(part.type == "aluminum electrolytic capacitor")` |
| `PROHIBIT_THRESHOLD` | "Zinc or zinc alloys with greater than 20% zinc" | `fail_if = material.zinc_pct > 20` |
| `PROHIBIT_UNLESS` | "…If approved by the Government… shall have a Type II supplementary treatment" | adds `unless = …` |
| `DERATE_FACTOR` | "Derate circuit breakers by multiplying the current rating by…" | `limit(part.current <= rating * factor)` |
| `MIN_THICKNESS` | "less than 40 micro inches of silver" | `fail_if = plating.silver_thickness_uin < 40` |
| `AGE_LIMIT` | "date codes more than 5 years old" | `fail_if = part.date_code_age_years > 5` |
| `EVIDENCE_PROCEDURE` | "Documented procedures shall ensure…" | `evidence(needs = "…", check = "manual")` |

**Rules for output:**
- Same input always gives the same output (no randomness, patterns applied in
  a fixed order, the spaCy model version pinned).
- Each translation records **which pattern(s)** produced it.
- If nothing matches, the code is `manual("<req id>")` and the status is
  "Needs manual translation".
- **Translator slot:** the translator is one interface
  (`translate(requirement) -> Translation`). A local model (e.g. Gemma) can be
  added later as a second translator for leftovers only, its output marked
  "model draft".

**Code format.** Valid Python syntax so the later checker can read it safely
with `ast` (never executed). Example:

```python
rule("C.3.4.11",
  applies_to = ["material", "plating"],
  fail_if    = material.zinc_pct > 20,
  unless     = government_approval
               and plating.spec == "ASTM B633"
               and plating.supplementary_type == "II",
  callout    = "Zinc plating per ASTM B633 Type II, Gov't approval ref ___")
```

**Vocabulary.** Field names (`material.zinc_pct`, `part.date_code_age_years`, …)
come from `vocabulary.py`, draft Pydantic models (`Part`, `Material`,
`Plating`, `Assembly`). The translator only emits fields that exist there.

**Coverage report** (`coverage-report.csv` plus a summary printed on screen):
per area and overall, how many requirements were translated, by which
pattern, and how many need manual translation. This is the measure for
deciding later whether a local model is needed.

## Part 3 — Review page (HTML, layout B)

`requirements-review.html`, one self-contained file.

**Table**, one line per requirement: Req number + title · Source rows · Area ·
Type (Data check / Evidence / Needs manual) · Translated by (pattern ID or
manual) · Status · Reviewed by · Approved by.

**Click a line** to open it: original text on the left with each row number
shown, editable code on the right; below, Reviewer notes, Reviewed date,
Approved date, and "Applies to equipment categories" (Section 4.1.2 defines
equipment categories; default all).

**Status:** Draft → Reviewed → Approved, or Rejected. Reviewed requires a
Reviewed by name; Approved requires an Approved by name. Entering a name fills
today's date, editable. The page checks that edited code is valid Python
syntax and flags it if not; it never runs the code.

**Finding things:** search (number, title, text, code); filters by Area, Type,
Status, Translated by; counts at the top.

**Saving:** **Save** downloads `requirements-review-YYYY-MM-DD.csv`; **Load**
restores a saved CSV. Warns before closing with unsaved changes; keeps a
backup in the browser between saves.

**Saved CSV columns** (PostgreSQL-import friendly):
`req_id, title, source_rows, source_text, area, type, translated_by,
categories, code, status, reviewed_by, reviewed_date, approved_by,
approved_date, notes`. `source_rows` like `7102-7104;7105-7109`.

## One command

`python run.py <spec>.csv --profile profiles/<name>.yaml` builds the
requirement list, translates it, writes the coverage report, and produces the
review page and the starting CSV. Output file names include the specification
name so reviews for different customers don't overwrite each other.

## Deliverables

- `build_requirements.py`, `translate.py`, `patterns/`, `vocabulary.py`, `run.py`
- `profiles/generic.yaml` and `profiles/mil-std-11991c.yaml` (worked example)
- Test proving the program code contains no MIL-STD-11991-specific text, and a
  small made-up second specification with different numbering and wording, to
  prove a new profile works without code changes.
- `requirements-review.html`, `requirements-review-initial.csv`,
  `coverage-report.csv`
- `wheels/` and `install_offline.sh` for offline install
- Tests: segmentation (multi-row requirements, footer/TOC removal, row numbers
  kept), each pattern on real sentences from the standard, same-output-twice,
  and no-network.

## Decided by the user

- spaCy, not NLTK.
- Section numbers that repeat in the source (e.g. two `C.2.5.5`) get a suffix
  (`C.2.5.5-b`) so IDs are unique.
- Pattern files are readable plain files so engineers can add patterns
  without changing program code.
- Works with different specifications from different customers.

## Builder's calls (check them)

- Profiles as YAML files, one per specification.
- Sentence mode as the fallback for specifications without numbering.
- Numbered sub-lists `(1) … (10)` stay inside their parent requirement.

## Left to the builder

- Exact regexes and spaCy rules, validated against the file.
- Page styling (plain and readable, close to the approved mockup).
- Which further patterns to add after seeing the first coverage report.
