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

## Development setup (uv)

```bash
uv sync                      # creates .venv from pyproject.toml + uv.lock
uv run pytest                # translator tests
uv run python run.py --help
cd webapp && uv run python manage.py runserver 127.0.0.1:8000
```

## Install (no network)

1. On a machine **with** internet access, once: `bash scripts/build_wheels.sh`
   (fills `wheels/` with every package for Linux/WSL and Windows, Python 3.12).
2. Move the whole folder into the building per your site's transfer procedure.
3. On the offline machine: `bash install_offline.sh`
   (installs only from `wheels/`, then runs the tests).
4. Before each session: `. .venv/bin/activate`

## The three commands

```bash
# 1. Draft a profile for a new customer specification, then edit it
python run.py customer-spec.csv --suggest-profile > profiles/customer-x.yaml

# 2. Build, translate, and produce the review page
python run.py customer-spec.csv --profile profiles/customer-x.yaml
#    -> out/customer-x/customer-x-requirements-review.html          (open in a browser)
#    -> out/customer-x/customer-x-requirements-review-initial.csv   (same data as CSV)
#    -> out/customer-x/customer-x-coverage-report.csv               (how much was translated)

# 3. Check a saved review (valid code, known fields, sign-off names)
python run.py --check-review customer-x-requirements-review-2026-12-06.csv
```

Example: `python run.py mil-std-11991.csv --profile profiles/mil-std-11991c.yaml`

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
5. Run `python run.py --check-review <saved>.csv` before handing over.

"Needs manual translation" means no pattern matched. The engineer writes the
code by hand, or adds a pattern (below) so the next run covers it.

## Writing a profile

Copy `profiles/mil-std-11991c.yaml`, which is commented line by line. A profile sets:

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

## Adding a pattern

Patterns are plain YAML. Shared ones are in `patterns/shared.yaml` (read its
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

Field names must exist in `reqtool/vocabulary.py`. The tool refuses to load a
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

## Web app (demo)

A Django + SQLite app for reviewing in the browser: a list of specifications,
an upload page, a summary per specification, and a page per requirement with
code editing, sign-off and **saved pass/fail test data**.

```bash
. .venv/bin/activate
cd webapp
python manage.py migrate                      # first time only: creates db.sqlite3 in the repo root
python manage.py runserver 127.0.0.1:8000     # open http://127.0.0.1:8000/
```

- Engineers use it through Remote Desktop on this machine; it only listens on 127.0.0.1.
- **Bootstrap is loaded from the CDN** (cdn.jsdelivr.net), so the browser needs internet
  access for styling. Replace it with a local copy before it goes inside the building.
- Settings come from environment variables (for the later Docker step):
  `REVIEW_DB` (SQLite path), `REVIEW_DEBUG` (1/0), `REVIEW_SECRET_KEY`.
- Reviewed and Approved need typed names and, for `rule(...)` code, one test expected to
  pass that passed and one expected to fail that failed, on the current code. Changing the
  code makes old tests stale and sets a signed-off requirement back to Draft.
- **Download review CSV** on a spec page gives the same columns as before, so
  `python run.py --check-review <file>` works on it.

Tests: `cd webapp && python manage.py test reviews`

## Development

```bash
pytest -q                             # translator tests
(cd webapp && python manage.py test reviews)   # web app tests
node --test tests/js/*.test.mjs       # review page logic tests (Node, development only)
```

Later options already allowed for: a local language model (e.g. Google's
downloadable Gemma models) can implement the `Translator` interface in
`reqtool/translate.py` for requirements the patterns leave as manual. The
saved review CSV columns are fixed for a future import into PostgreSQL/Django.
