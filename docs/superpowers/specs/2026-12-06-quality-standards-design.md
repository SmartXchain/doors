# Quality Standards in the Translator and Review Site — Design

Date: 2026-12-06
Status: Approved by the user 2026-12-06 (may change after running the app)

> **AS9145 is deferred** until the user has a copy. Where this document mentions
> AS9145 phases or design outputs, read MIL-STD-31000C TDP elements instead.
Builds on: `2026-12-06-django-review-app-design.md` (web app on `main` + `feature/not-needed`)

## Intent and the why

The product is a **technical data package (TDP)** per **MIL-STD-31000C**. The
**specification review** is one step of building it, and is also a step of the
design phase in **AS9145**. The core of the tool stays the same: turn a
customer's requirements (two columns: line number, text) into code that will
later check drawings and models.

The user's priority, in order:
1. **The parser/translator gets the requirements right.** Today many items arrive
   as "Needs manual translation" that are not requirements at all (in the
   MIL-STD-11991C example, 133 of 546 have no "shall" or "must").
2. Upload.
3. Review (engineers).
4. Approval (quality enforces, per **AS9100**), with key characteristics per
   **AS9103**.

The test panel ("checker") stays on the requirement page. Running approved code
against real drawings/models is later.

## Decided by the user

- Apply AS9100, AS9103, AS9145 and MIL-STD-31000C terms and rules to the
  translator and the pages.
- Requirement words (shall, should, may, can, will, …) drive the classification,
  and a **table explaining them is shown at the top of the review page** so
  engineers interpret requirements the same way.
- Two kinds of upload, both two-column CSV and **processed identically**:
  **Specification** (customer) and **Technical data package** (TDP
  requirements). The landing page shows both.
- Engineers review on the site; **quality signs Approved on the site**.
- Earlier decisions stand: Not applicable (button, code cleared, type
  Informational, back to the spec page); typed names; Bootstrap from CDN for the
  demo; everything else offline.

## Goals

1. **Requirement strength** for every sentence and every requirement, from its
   words, set by the translator.
2. Only **mandatory** text becomes a requirement to translate and test;
   everything else is classified so the engineer is not asked to translate it.
3. Upload asks for **Document type**; landing page groups by type.
4. Sign-off enforces AS9100 independence and justification.
5. Key characteristics (AS9103) recorded per requirement.
6. Each requirement tagged with the design/TDP deliverable it feeds
   (MIL-STD-31000C).
7. The review CSV export carries the new fields so it can be filed in the TDP.

## Non-goals

- Running approved code against drawings or models (later).
- Reproducing text of the standards. Labels and short paraphrased help only.
- Logins/roles. Names stay typed; "quality" is whoever signs Approved.
- Docker, PostgreSQL.

## Anti-goals

- A "shall" sentence classified as non-mandatory and silently dropped. Every
  mandatory sentence must be translated or visibly flagged.
- The same person as Reviewed by and Approved by.
- Not applicable without a written justification.
- Any change to the offline rule: the translator and site make no network calls
  (CDN Bootstrap excepted, as before).

## 0. Translation knowledge base (`standards/definitions.yaml`)

One versioned file holds every definition and rule the translator uses beyond
the customer profile and patterns: requirement strengths and their words and
phrases (MIL-STD-961/962), list lead-ins, document types (DoDM 4120.24, with
handbooks capped at Recommended), document sections (spec sections 1, 2 and 6
and standard section 3 are Descriptive; appendices mandatory or informational by
their own statement), verification methods, quality terms (AS9100/AS9103:
key characteristic, critical item, special requirement, not applicable,
counterfeit part), AS9145 phases and design outputs, and MIL-STD-31000C TDP
elements mapped to deliverables.

- Applied **deterministically**: the same text and the same file version always
  give the same result (the "small model" is this file plus spaCy, no LLM).
- Each upload records the file's `version` and SHA-256 fingerprint; the spec
  page shows them, and the review CSV carries them.
- Paraphrased only; entries marked `verify: true` are checked by quality
  against licensed copies before use. Editing the file bumps `version`.
- The page's strength table and help texts are read from this file, so the
  page and the translator never disagree.

## 1. Requirement strength (translator, `reqtool/`)

Each sentence gets a **strength** from its words (whole words, case-insensitive,
first match in this priority order):

| Strength | Words (default) | Meaning shown to engineers | Translator does |
|---|---|---|---|
| Mandatory | shall, must (and "shall not") | Required; must be verified | Translate; untranslated → manual / +PARTIAL |
| Recommended | should | Recommended practice; adopt or justify | Flag; engineer decides |
| Permissive | may | Allowed, not required | Informational |
| Capability | can | Possible, not required | Informational |
| Declarative | will | Statement of intent or of the customer's own action | Informational |
| Descriptive | none of the above | Definition, heading, note, background | Informational |

- Negations stay with their word ("shall not" is Mandatory; "need not" and
  "is not required" are Permissive).
- The word lists are **per profile** (`strength_words:` mapping), defaulting to
  the table. Some customers use "will" for mandatory text; their profile moves
  it. This replaces `requirement_words` / `nonmandatory_words` (old keys still
  read, mapped onto the new one).
- A requirement's strength = strongest sentence in it.
- **Requirement type** after translation:
  - Mandatory → as today: Data check / Evidence / Needs manual translation.
    `+PARTIAL` counts untranslated **mandatory** sentences only.
  - Recommended → new type **Recommendation**, code `manual("id")`; the engineer
    adopts it (writes code) or marks Not applicable with justification.
  - All others → **Informational**, code blank, translated_by `strength:<name>`.
- Accuracy is measured: a labelled fixture of sentences from the public
  MIL-STD-11991C (strength expected per sentence) must classify 100% correctly,
  and the full-file run reports counts per strength before/after.

## 2. Pages

**Upload**: new required field **Document type** — Specification / Technical
data package. Stored on the record.

**Landing page**: two sections, **Technical data packages** then
**Specifications**, same columns as now. One Upload button. Breadcrumbs carry
the type (e.g. *Technical data packages › ACME TDP Rev A › 3.2.1*).

**Requirement-strength table** (the "review page" = requirement page): a compact
card at the top with the table above (strength, words, meaning). In the original
text, the requirement words are **highlighted** in the strength's colour, and
each line shows its strength. The same table is collapsible on the spec page.

**Spec summary** adds: counts per strength; key characteristics; Not applicable;
counts per deliverable.

**Requirement table** adds columns Strength and KC, and filters for both.

## 3. Sign-off (AS9100)

- **Reviewed** (engineering): Reviewed by. Rule code still needs the passing and
  failing current tests (unchanged).
- **Approved** (quality): Approved by, which **must differ** from Reviewed by
  (compared trimmed, case-insensitive). Message: "Approved by must be a different
  person from Reviewed by (independent approval)".
- **Not applicable**: the button now requires a **justification** (new field,
  required, shown on the page and exported). Quality still approves it: Not
  applicable is the engineer's decision; it then goes through Approved like any
  other requirement. *Builder's call*: implemented as an **applicability** field
  (Applicable / Not applicable) separate from status, so a Not applicable item
  can be Reviewed and Approved. Migration converts status "Not applicable" →
  applicability Not applicable, status Reviewed.
- Informational items: Reviewed and Approved by reading (no tests), like
  evidence/manual today.

## 4. Key characteristics (AS9103)

- Fields: **Key characteristic** (yes/no) and **KC note** (what varies and why it
  matters).
- The translator **suggests** KC when the text names a key/critical
  characteristic or gives a toleranced or limiting numeric value on a feature;
  the page shows "Suggested: …" and the engineer confirms. Suggestion never sets
  the flag by itself.
- Help text on the field paraphrases the definition: a feature whose variation
  significantly affects fit, form, function, performance, service life or
  producibility and so needs specific variation control.

## 5. Deliverable tag (MIL-STD-31000C)

- Field **Feeds deliverable**: which part of the TDP the requirement must appear
  in or be checked against. Choices and their MIL-STD-31000C element (4.4 a-g,
  4.5) are in `standards/definitions.yaml` (`deliverables`).
- Default suggested from the requirement's words (cues), then from its area;
  the engineer can change it.

## 6. Export

Review CSV keeps the current columns in the same order and **appends**:
document_type, strength, applicability, na_justification, key_characteristic,
kc_note, deliverable. `run.py --check-review` and the old single-file page must
still load it (extra columns ignored or shown).

## Builder's calls (check them)

- Strength words and priority as in the table; "will" Declarative by default.
- Recommendation is its own type; the engineer must adopt or justify N/A.
- Applicability separated from status (so quality can approve an N/A).
- KC is suggested, never auto-set.
- Deliverable list starts as in §5 and lives in a YAML file.
- Help texts are paraphrases, not quotations of the standards.

## Left to the builder

Colours, wording of messages and help text, exact KC suggestion cues, layout of
the strength card.

## Settled after the builder check

- **"will"**: Declarative by default, including the MIL-STD-11991C profile (only
  1 of 546 requirements there depends on "will" alone, and it is explanatory
  text). Customers who use "will" as mandatory move it in their profile.
- **Negation phrases** ("need not", "is not required", "not mandatory") are part
  of the per-profile `strength_words` (Permissive by default); "shall not" /
  "must not" stay Mandatory.
- **Strength fixture**: about 60 sentences from the public MIL-STD-11991C chosen
  to cover every word, negations, "will", and list items under a "shall"
  lead-in. Labelled by **meaning** (as a reviewing engineer would read it), not
  by the word rules; the labels are listed in the plan for the user to check.
  A list item under a "shall" lead-in ("…shall include: a. …") is Mandatory.
- **Existing uploads**: development data; delete the database and re-upload. No data migration.
- **Scope of the CLI and the old single-file page**: `reqtool` computes
  strength, so `run.py` output and the review CSV gain the column; the old page
  just tolerates the new columns. The strength table and highlighting are in the
  Django site only.
- **`run.py --check-review`** enforces the new rules too: Approved by differs
  from Reviewed by; Not applicable needs a justification.
- **"should" inside a Mandatory requirement** is flagged with a `# NOTE` line in
  the code (like untranslated "shall" sentences) but does not add `+PARTIAL`.
- **Area → default deliverable** mapping lives in `standards/deliverables.yaml`
  next to the list: Parts list → Parts list / associated list; Material
  selection and Prohibited materials → Material and finish callouts; Design
  requirements → Drawing notes; Other → Other.
- **Recommendation**: adopting it means writing `rule(...)` or `evidence(...)`
  code (then normal rules apply), or marking Not applicable with justification.
  It cannot be Approved while its code is still `manual(...)`.
- **Saving code on a Not applicable item** sets applicability back to Applicable
  and status to Draft. Rejected is unchanged.

## Bulk approval of Informational items (decided by the user)

- **Review is one at a time**: an engineer opens each Informational item and marks
  it Reviewed (name, date), as for any requirement.
- **Approval can be in bulk**: on the spec page, quality can approve **all
  Informational items that are Reviewed** in one action. The action:
  - lists the items it will approve and asks to confirm;
  - takes one typed Approved by name, which must differ from each item's
    Reviewed by (items where it is the same name are skipped and listed);
  - records Approved by and today's date on every item it approves;
  - never touches items that are not Informational or not yet Reviewed.
