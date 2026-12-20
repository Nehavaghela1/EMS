# Performance — the full build plan

Neha's instruction, 16 Dec: build performance properly, end to
end. Every missing parameter. No compromise on functionality.
**Backend first** — the missing tables and columns — then the
screens on top of them. Both the **admin configuration side** and
the **employee view**. Good screens *and* a solid backend, not one
or the other.

Read `PERFORMANCE_SPEC.md` first. It records what the module has
to be able to do. This file records the order it gets built in,
and why that order.

## The principle behind the order

The appraisal template is the spine. In Zoho almost every setting
lives inside it: which review types run, which evaluation methods
each type uses, who the raters are, how many reviewer levels,
the rating bands, the weights, the normalization curve, and how
results are published.

So the template's **data model is designed once, completely, in
package 1** — all tables, all columns, including the ones whose
screens come later. A model built in halves gets rewritten in
halves, and every rewrite is another migration and another red CI.

## The packages

### 58 — Template foundation
**All** template tables and backend, plus wizard steps 1–4 and the
employee's own view.

- `appraisal_templates` — the named, reusable template
- `appraisal_template_sections` — per review type × evaluation
  method: ratings, comments, mandatory
- `appraisal_template_reviewer_levels` — the ordered chain
- `rating_bands` — named bands with ranges
- `appraisal_template_weights` — module weight per method
- `multi_rater_types` — Peers / Manager / Junior / Senior, company
  list, each with "disable decline"
- `review_raters` — who rates whom, in a cycle
- `performance_cycles.template_id` — a cycle now comes from a
  template

Screens: the template list, wizard steps 1 Basic → 2 Self
appraisal → 3 Multi-rater → 4 Manager review, and the employee's
"My appraisal" view.

### 59 — Ratings, weights, normalization, publish
Wizard steps 5–7 on the tables package 58 already created, plus
the arithmetic: weighted module score, final rating from the
bands, the normalization curve, and the publish step.

Nothing new in the schema except the normalization distribution
and publish settings, which 58 creates empty.

### 60 — Evaluation methods: KRA, Skill Set, Competency
Three models EMS does not have at all, as first-class evaluation
methods that slot into the template sections built in 58. Plus
skill levels, skill weight, the potential bands and the nine-box
matrix that depends on them.

### 61 — Appraisal review rules
Section order, the nine restrictions (notice period, probation,
hide multi-rater status, and the rest), employee feedback on the
appraisal with automatic reopen conditions, and the salary-hike
link (percentage or amount).

### 62 — Continuous review
The recurring year-round review, reusing the reviewer-level
machinery from 58.

### 63 — Permissions on performance
Apply the existing `PermissionScope`
(`own < team < department < location < company`) to every
performance route and screen. Plus performance administrators,
normalization manager, and cycle-deletion limits. **This is
wiring, not invention** — the catalogue already exists.

### 64 — The polish layer
Rename terms, integration (LMS, attendance and leave metrics,
OKR), e-signature on appraisal letters, export restrictions and
the nine-box report.

## Rules that apply to every package here

- **Backend first, proved, then screens.** Full suite green
  locally, break-each-test, mutmut on the new service — before any
  screen is written.
- **Both sides, every time.** Admin configuration *and* the
  employee's own view. A package where the admin can configure
  something no employee can see is not finished.
- **Nothing hardcoded to one country.** Currency and dates through
  the country pack, as prompt 36 requires.
- **Money is `Decimal`** with explicit `ROUND_HALF_UP` — salary
  hikes included.
- **Rule 13**: no money figure on screen the backend did not
  compute. **Rule 14**: a control either does the thing or it is
  not there.
- Every new table inherits `TenantBase` and gets its RLS policy in
  the same migration. Another tenant's record is **404, not 403**.
- Screens use the `shared/ui` primitives. No inline styles, no raw
  `<select>`.
- Before any push: the **full** backend suite and the **full**
  vitest suite, locally, watched green, every failure fixed in one
  go.

## What this does not change

EMS already has goal approval with progress history, PIPs with
check-ins, and separation decisions. **Zoho has none of those.**
None of these packages removes or rewrites them; the template
work sits alongside.
