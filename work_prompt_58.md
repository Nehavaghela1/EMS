# work_prompt_58 — Performance package 1: the appraisal template

Branch: `feat/58-appraisal-template`, cut from **green main**.
Do not start until `work_prompt_57.md` is merged and main is
green.

Read `PERFORMANCE_SPEC.md` and `PERFORMANCE_BUILD_PLAN.md` in the
repo root before writing anything. This prompt builds **package
1** of seven.

## What exists today, so you don't rebuild it

`app/modules/performance/` already has 13 models and 39 routes:
cycles, questions, cycle config, participants, answers, goals
(with approval flow and progress history), reviews, summaries,
PIPs with check-ins, and separation decisions.

**Keep all of it.** This package adds the template layer
alongside, and makes a cycle able to come *from* a template. It
does not rewrite goals, PIPs or separations.

`ReviewerRole` currently has `self`, `manager`, and `peer` — with
a comment saying peer is "not currently implemented in endpoints
or UI". This package implements it properly.

## Build order — do not deviate

1. **All** the tables below, in one migration, with RLS.
2. The services and routes.
3. **Stop.** Full backend suite, break-each-test, mutmut on the
   new service. Commit.
4. Then the screens, in a second commit.

The whole data model is designed now, including columns whose
screens arrive in package 59. A model built in halves gets
rewritten in halves, and every rewrite is another migration and
another red CI.

---

# Part A — the backend

Every table inherits `TenantBase` and gets an RLS policy **in the
same migration**. Another tenant's record is **404, not 403**.

### `appraisal_templates`

The named, reusable template. A company builds several and reuses
them.

- `name` (required), `description`
- `includes_self_review`, `includes_multi_rater`,
  `includes_manager_review` — booleans; which review types run
- `includes_normalization` — boolean
- `is_active`
- Publish settings, created empty for package 59:
  `publish_mode` (manual / automatic), `publish_outcomes` (JSON),
  `allow_employee_feedback` (boolean)
- audit columns

Name is **unique per company**.

### `appraisal_template_sections`

One row per **review type × evaluation method**. This is what
makes steps 2, 3 and 4 of the wizard the same shape.

- `template_id`
- `review_type` — self / multi_rater / manager
- `method` — kra / goals / competency / review_questions
- `enabled`, `has_ratings`, `has_comments`
- `ratings_mandatory`, `comments_mandatory`
- `display_order`

Unique on `(template_id, review_type, method)`.

`kra` and `competency` have no models yet — they arrive in package
60. The enum carries them now so no migration is needed later;
a section for a method whose model does not exist yet is simply
not selectable in the screen. **Say in the report how you handled
that.**

### `appraisal_template_reviewer_levels`

The reviewer chain. Replaces "one manager, one level".

- `template_id`
- `level_order` (1, 2, 3 …)
- `source` — reporting_to (more sources later)
- `depth` — how many steps up the chain this level walks
- `requires_approval` — for "enable review approval for only the
  final level review"

Unique on `(template_id, level_order)`.

### `multi_rater_types`

A company-level list: Peers, Manager, Junior, Senior — and the
company can add more.

- `name` (unique per company)
- `disable_decline_rating` (boolean)
- `display_order`

Seed the four defaults for a company on first use. **Do not
hardcode them in logic** — they are data, and a company may
rename or remove them.

### `review_raters`

Who rates whom, in one cycle. This is multi-rater made real.

- `cycle_id`, `employee_id` (the person being rated)
- `rater_id` (the person rating)
- `rater_type_id` → `multi_rater_types`
- `status` — pending / submitted / declined
- `declined_reason` (nullable)
- `selected_by` — employee / manager / admin
- audit columns

Rules enforced in the database and the service:

- **A rater may appear once per employee per cycle.** Unique on
  `(cycle_id, employee_id, rater_id)`.
- **Nobody rates themselves** as a multi-rater — the self review
  is its own review type.
- A rater count outside the template's min/max is rejected.
- Declining is refused when the rater's type has
  `disable_decline_rating` set.

### Multi-rater settings on the template

Columns on `appraisal_templates`:

- `multi_rater_selected_by` — employee_or_manager / manager_only
- `multi_rater_min`, `multi_rater_max` (integers)
- `multi_rater_add_reportees_default` (boolean)
- `multi_rater_can_view_self_appraisal` (boolean)

### `rating_bands`

Named bands with ranges — Outstanding 4.1–5.0 and so on. Created
now, used by package 59.

- `template_id`, `name`, `min_score`, `max_score` (both
  `Decimal`), `display_order`
- Bands on one template **must not overlap**. Enforce it in the
  service and test it.

### `appraisal_template_weights`

Module weight per evaluation method, for package 59's arithmetic.

- `template_id`, `method`, `weight` (`Decimal`)
- When weights are enabled, they must total 100. Enforce and test.

Also on `appraisal_templates`, created empty for 59:
`rating_type`, `rating_decimal_places`, `rating_allow_na`,
`restrict_editing_final_rating`, `normalization_distribution`
(JSON).

### Linking a cycle to a template

Add `template_id` (**nullable**) to `performance_cycles`.

- Null means an old cycle configured by hand. **Every existing
  cycle keeps working exactly as it does today.** This is not
  negotiable and it is test E3 below.
- When a cycle has a template, the template decides which review
  types run, which methods appear, the reviewer levels and the
  rater rules.

## Routes

Templates: list, create, read, update, delete (refuse deleting a
template a cycle uses — say so clearly, do not cascade), and
duplicate (Zoho clones templates; it saves real work).

Sections, reviewer levels, rating bands and weights: read and
replace per template.

Multi-rater types: list, create, update, reorder, delete.

Raters: list for a cycle and employee; add; remove; decline with
a reason.

**The employee's own view** — this is half the package:
`GET /performance/my-appraisal` returning, for the signed-in
employee: their current cycle, which review types apply to them,
their own sections to fill in, their deadlines, and their
multi-rater status **only if the template allows it**.

## Tests — before any screen

- T1 a template with no name is rejected; a duplicate name in the
  same company is rejected; the same name in another company is
  fine.
- T2 sections are unique per (template, review_type, method); a
  duplicate is rejected.
- T3 reviewer levels keep their order, and re-ordering them does
  not lose a level.
- T4 rating bands that overlap are rejected.
- T5 weights that do not total 100 are rejected when weights are
  on, and ignored when off.
- T6 a rater cannot be added twice for the same employee and
  cycle.
- T7 an employee cannot be their own multi-rater.
- T8 adding more raters than `multi_rater_max`, or submitting with
  fewer than `multi_rater_min`, is rejected.
- T9 declining is refused when the rater type has
  `disable_decline_rating` set, and allowed when it does not.
- T10 with `multi_rater_selected_by = manager_only`, an employee
  choosing their own raters is rejected; with
  `employee_or_manager`, it is allowed.
- T11 a template in use by a cycle cannot be deleted.
- T12 duplicating a template copies its sections, levels, bands
  and weights — and copies **no** cycles or raters.
- T13 `/my-appraisal` returns only the signed-in employee's data,
  and hides multi-rater status when the template says to.
- T14 another tenant's template, rater and band are each **404**.
- E3 **every existing cycle, with `template_id` null, behaves
  exactly as before the migration** — same participants, same
  answers, same reviews.

## Gate for Part A

Under `TZ=UTC`, using **`venv`, never `.venv`**: ruff, format,
mypy, one alembic head, `alembic check`, the **full** backend
suite once — green, watched, locally.

Then break each new test one at a time, confirm the right one
goes red, restore, show the MUTATION grep is empty. Then **run
mutmut on the appraisal-template service** and paste the real
output.

Commit Part A. Only then start Part B.

---

# Part B — the screens

Both sides. A package where an admin can configure something no
employee ever sees is not finished.

## Admin: Settings → Performance

The spec's sub-navbar, built as sections that exist now and have
room for packages 59–64:

- **Appraisal Templates** — the list, with create, edit,
  duplicate, delete
- **Multi-Rater Types** — the editable list
- The existing performance settings, kept

## The template wizard — steps 1 to 4

One wizard, stepped, with the step list down the left as in the
spec. Steps 5–7 appear in package 59; leave their slots visible
and clearly marked as not yet configurable rather than hiding
them, so the shape is honest.

**Step 1 — Basic details.** Name, description, which review types
are included, whether normalization runs. The steps that follow
change with these choices: no multi-rater selected means no step
3.

**Step 2 — Self appraisal.** The method grid: each method a row,
with ratings and comments columns, each having a mandatory
checkbox underneath. Methods whose models do not exist yet are
shown as coming, not silently missing.

**Step 3 — Multi-rater.** The same grid, plus: add reportees as
raters by default; selected by **employee or reporting manager**
vs **reporting manager only**; min and max rater count; allow
raters to view the self appraisal.

**Step 4 — Manager review.** The same grid, plus the reviewer
levels: a source, a depth, **add reviewer level**, the resulting
chain shown in words ("2 levels of Reporting To"), and the
final-level approval switch.

## Employee: My Appraisal

The other half. The signed-in employee sees their current cycle,
their deadlines, the sections they have to fill in, and their
own self-review. Multi-rater status appears **only if the
template allows it** — when hidden, it is absent, not greyed
out (**Rule 14**).

## Manager: choosing raters

Where the template says `manager_only`, the manager picks the
raters for their reportees, within the min and max. Where it says
`employee_or_manager`, the employee can too. The control is
**absent** for whoever is not allowed, not present and failing.

All of it on the `shared/ui` primitives. No inline styles, no raw
`<select>`. Dates through the country helpers.

## Gate for Part B

`npm run lint`, `tsc -b && vite build`, the **full** vitest run —
green, watched, locally. Then the full backend suite once more,
since Part B may touch schemas.

**Push only when both suites are green locally.** Fix every
failure in one pass; do not push after fixing one.

---

## Report

- The tables created, and the enum you used for `method` —
  including how a method with no model yet is handled.
- Confirmation, with the test, that **existing cycles are
  untouched** (E3).
- How the rater rules are enforced: which in the database, which
  in the service.
- All fifteen tests, and the real mutmut output.
- What a template looks like for an employee, and what it looks
  like for their manager.
- Anything in the existing performance code this touched, and why.
- What is deliberately left for package 59, so nothing reads as
  missing when it is only not yet due.
