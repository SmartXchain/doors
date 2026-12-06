# Profiles, Revisions, Definitions Page and Navigation — Design

Date: 2026-12-06
Status: Draft for the user's review (builder check done)
Builds on: `2026-12-06-quality-standards-design.md` (merged to `main`)

## Intent and the why

A **profile** tells the translator how one customer's document is laid out: how a
requirement number looks, which rows are headings or page furniture, which sections
are in scope, which area each section belongs to, and how this customer uses
requirement words. Today profiles are YAML files that only a developer edits.

Engineers must be able to **create and edit profiles on the site**, the way they
would fill in a predefined form of definitions and formats, while still being able
to type a setting's text directly. Because a profile changes how requirements are
translated, profiles are **revision-controlled** like drawings, and every upload and
every translated item records exactly which profile revision, which data and which
definitions produced it.

The site also gets a **navigation bar**, a read-only **Definitions** page (the
knowledge base `standards/definitions.yaml`), and the Django **Admin** for managing
the people who sign.

## Decided by the user

- Profiles are made by **engineers**.
- Profile pages: a **list**, a **detail** page, and **create / edit** on the page.
  The page is organised in the sections of the settings table (below), each setting
  in its own text box, typed directly.
- A new profile **starts from the generic profile's settings**; the engineer
  **renames** it while creating.
- **Revision control** for profiles, drawing style: first release is **Rev –**, then
  **A, B, C …**. Old revisions are **never changed**.
- On the profile list, each profile has a button that **opens a window showing the
  changes** between revisions.
- Editing a profile **does not change existing uploads**. New uploads use the
  **latest** revision.
- An existing upload can be **re-translated with the newer revision**, which **saves
  a new upload**; the old upload never changes.
- Version controls: **profile revision**; **date version for the upload data**; and
  for translated code **the combination of profile revision and data version**.
- A **Definitions** page so anyone can read the definitions.
- Replace scattered buttons with a **navbar**: Home, Profiles, Specifications,
  Data packages, Definitions, Admin.
- **Admin** = Django's built-in admin, to **manage people**. No login page for the
  site yet.

## Goals

1. Engineers create, view and edit profiles on the site; each save is a new revision.
2. Every upload and every review CSV row records profile name, profile revision,
   data version and definitions version.
3. Re-translate an upload with a newer profile revision into a new upload.
4. Anyone can read the definitions on the site.
5. One navbar on every page.
6. A people list managed in Django admin, used for sign-off names.

## Non-goals

- Logins or roles for the review pages (later).
- Editing `standards/definitions.yaml` or pattern files on the site (they stay
  under file control; the Definitions page is read-only).
- Merging or comparing two uploads' review results.
- Deleting profiles or revisions.

## Anti-goals

- An old profile revision, or an existing upload and its sign-offs, changed by a
  profile edit or a re-translation.
- A saved profile that breaks uploads (invalid pattern, unknown setting, a name
  that is not a safe file name, `strength_words` that drop shall/must).
- Any network call (CDN Bootstrap excepted, as before).

## 1. Navbar and pages

| Navbar item | Page |
|---|---|
| Home | Overview: counts of specifications and data packages, items waiting for review and for approval, recent uploads |
| Profiles | Profile list |
| Specifications | Uploads of type Specification (today's landing table) + **Upload file** |
| Data packages | Uploads of type Technical data package + **Upload file** |
| Definitions | Read-only knowledge base |
| Admin | Django admin (`/admin/`) |

Breadcrumbs stay (Home › Specifications › name › requirement). The Upload page's
document type is preselected from the list it was opened from.

## 2. Profile pages

**List**: name, document kind, mode, current revision, date and engineer of the
last revision, number of uploads that used it; a **Changes** button per row that
opens a window (modal) listing each revision (rev, date, engineer, reason) with the
changed settings shown as a diff against the previous revision (added / removed).
A **New profile** button.

**Detail**: current revision's settings in the sections below, each with a short
plain explanation and an example; revision history; uploads that used each
revision; **Edit** button; an old revision can be opened read-only.

**Create / edit** (one form):

| Section | Settings |
|---|---|
| Document | Name, Document kind (specification / standard / handbook), Mode (numbered / sentence) |
| Finding requirements | Requirement number (`id_regex`), Lettered sub-items (`subitem_regex`) |
| Text to skip | Headings (`heading_regex`), Page headers/footers (`remove_regexes`, one per line), Table-of-contents lines (`toc_regex`), Rationale lines (`rationale_regex`) |
| Scope | Sections included / excluded (`include_prefixes`, `exclude_prefixes`, one per line) |
| Areas | Section prefix → area (`area_rules`, one rule per row) |
| Wording | Requirement words (`strength_words`, one strength per line, e.g. `Mandatory: shall, must, will`), Customer patterns file (`patterns_file`, choose from existing files) |
| Revision | **Changed by** (person), **Reason for change** (required on every save) |

- Create starts with generic's values and an empty name; the engineer names it.
- Recommended aids, both using the existing `--suggest-profile` logic and the
  translator:
  - **Suggest from a sample file**: upload a CSV; the boxes are filled with the
    suggestion (numbering style, page headers/footers, TOC); the engineer corrects.
    Nothing is saved.
  - **Try on a sample file**: run the form's settings on a CSV without saving and
    show requirements found, the first ~20 numbers and titles, unassigned rows,
    and counts per strength.
- **Checks on save**: every pattern compiles; settings are valid for the profile
  model; name is unique, lower-case letters/digits/dashes; `strength_words` rules
  from the knowledge base; reason and changed-by given. Errors shown beside the
  field; nothing saved when any fails.
- Saving with no changed setting is refused ("no changes").

## 3. Revisions and storage (decided by the user: in the database)

- Profiles and definitions live **in the database**, not in git. New models:
  - **Profile** (name, unique, fixed after creation) with **ProfileRevision** (rev
    letter, settings, created at, changed by, reason). Revisions are insert-only.
  - **DefinitionsVersion** (version number, the definitions content, fingerprint,
    loaded at, loaded by). The Definitions page shows the current one; uploads point
    to the one they used.
- First run seeds them from the current files: `profiles/generic.yaml` and
  `profiles/mil-std-11991c.yaml` become Rev –, and `standards/definitions.yaml`
  becomes the first DefinitionsVersion. After that the files are only seeds and
  examples; the site uses the database.
- The command line (`run.py`) keeps working with profile files; **Export** on a
  profile revision downloads it as a YAML file for that use, with a header naming
  the revision.
- Revision order: –, A, B … Z, AA, AB … (drawing practice; no letters skipped unless
  the user says so).
- **Builder's call**: a profile's **name cannot change after it is created** (uploads
  and `--profile` refer to it by name). To get a renamed profile, use **Save as new
  profile**, which starts a new profile at Rev – from the current settings.
- **Builder's call**: the comments in the seed YAML files become the form's help
  texts.

## 4. Version stamps on uploads and translated code

- Upload records: profile name, **profile revision**, **data version** = the upload
  date and time (`YYYY-MM-DD HH:MM`), definitions version and fingerprint (already
  stored).
- **Translation version** shown on the spec page, the requirement page, the bulk
  approval page and exported: `<profile> Rev <rev> · data <date-time> · definitions v<n>`.
- Review CSV appends columns `profile`, `profile_rev`, `data_version` after the
  existing ones; `run.py --check-review` keeps accepting older CSVs. `run.py` fills
  `profile_rev` from the profile's history (blank if none) and `data_version` with
  the run's date and time.

- **Decided by the user**: uploads made before this feature are development data; the
  database is deleted and re-created, and the user uploads again. No data migration,
  no handling of uploads without a revision.

## 5. Re-translate

- On an upload whose profile has a newer revision: **Re-translate with Rev X**.
- Creates a **new upload** from the same stored rows, with the latest revision, a
  new data version, and name `<old name> (Rev X)` (the engineer can rename it on a
  confirm page).
- **Decided by the user: everything carries over except what changed, and changes
  need review.** A requirement in the new upload is matched to the old one by its
  number. If its source text and its new automatic translation are the same as the
  old upload's, it carries over everything: code, type, status, names and dates,
  applicability and justification, key characteristic and note/owner, deliverable,
  notes and tests. Otherwise it is **Draft**, with the old decisions shown beside it
  for reference and the reason ("text changed", "translation changed", "new
  requirement"). Requirements that disappeared are listed on the new upload's page.
- **Builder's call (check it)**: the translation compared is the automatic one (type,
  translated by, code before any hand edit), so a hand-written code carries over when
  the profile change did not affect that requirement.
- The two are linked: the new one says "re-translated from …", the old one shows
  "superseded by …". The old one, its code, tests and sign-offs are unchanged.

## 6. Definitions page

Read-only rendering of `standards/definitions.yaml`: version and fingerprint at the
top; sections for requirement words (the same table as the review page), lead-ins
and heading cues, document types, document sections, appendix status, verification
methods, quality terms (meaning, source, cues), TDP elements and deliverables. Each
entry shows its meaning and source. Text is escaped; nothing is editable.

## 7. Admin and people

- `/admin/` is Django's built-in admin. **Builder's call (check it)**: Django admin
  cannot open without a user, so it uses Django's own built-in login with a user
  created once by `python manage.py createsuperuser`. The review pages stay without
  login, as today.
- New model **Person**: name (unique), role (Engineer / Quality / Both), active.
  Managed in admin.
- **Builder's call (check it)**: sign-off and profile forms keep a typed name box
  but suggest active people (a list to pick from); a name that is not an active
  person is refused with "not in the people list — add them in Admin". Reviewed by
  needs role Engineer or Both; Approved by needs Quality or Both; profile Changed by
  needs Engineer or Both. While the people
  list is empty, any typed name is accepted (so the demo still works).

## Left to the builder

Layout, colours, wording of help texts and messages, how the diff is drawn, exact
file format of the history files, the Home overview's figures.
