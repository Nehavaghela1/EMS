# work_prompt_53 — Three screens that lie, and one checklist that cannot do its job

Branch: `feat/53-templates-clearance-notifications`, stacked on
`feat/47-settings-rollout`. Commit in 3 parts, push, open a PR.
Never merge, never push to main.

**Finish 47 and 52 first.** This is from Neha's review of the
converted pages on 16 Dec.

## 1. The payslip template screen shows fake previews

`frontend/src/modules/settings/pages/PayrollTemplatesPage.tsx`

The three "layout" cards are grey bars drawn in markup. They are not
loading skeletons and they are not empty data — they are decoration
pretending to be a preview. A user picks a layout without seeing it.

**The backend is already there.** `DocumentTemplate` stores `kind`,
`layout`, `options` and `is_default` per company, and there are seven
routes, including:

```
POST /payroll/document-templates/{kind}/{layout}/preview
```

That endpoint exists and nothing calls it.

Build it properly:

- Each layout card shows a **real preview** from that endpoint, with
  the company's own values — its name, its currency, its date
  format, a sample employee.
- The default layout is marked, and choosing a different one saves
  through `POST /{kind}/{layout}/default`.
- `options` is editable where the catalogue says a layout has
  options, and what is saved is what is previewed.
- While a preview loads, show a loading state that **reads as
  loading** — not a static grey bar that looks like content.
- If a preview fails, say so. Do not fall back to decoration.

Neha's requirement, in his words: once you change it here and save,
that is the company's finalised template and that is what goes out.
Confirm in the report that a saved default is what the payslip job
actually uses — read the send-payslip path and check, do not assume.

## 2. Exit clearance cannot be assigned to a department

`ClearanceChecklistItem` is keyed on company and `function`
(`it`, `finance`, `hr`) and nothing else. Every department in the
company gets the same list. What Neha asked for does not exist:

> An admin makes a checklist and assigns it to a department. Those
> are the defaults, and they can still be edited or added to.

Build it:

- A checklist item may be **company-wide** (as today) or scoped to a
  **department**. Nullable department, null meaning everyone.
- An employee's checklist is the company-wide items **plus** their
  department's. A department item may also switch off a company item
  for that department — decide how, say which you chose, and make it
  obvious in the screen which items came from where.
- Existing rows stay company-wide. The migration changes no
  behaviour for anyone.
- The screen: pick a department (or Company-wide), see its list, add,
  edit, reorder, remove. An item inherited from company-wide is
  visibly inherited, not a copy someone can edit by accident.

**This changes who can be signed off**, so it is behaviour, not
presentation. Tests:

- C1 an employee in a department gets company items plus their
  department's, and not another department's.
- C2 clearance cannot be signed off while any applicable item is
  unticked — including an inherited one.
- C3 existing companies see exactly what they saw before the
  migration.
- C4 another tenant's checklist is 404, not 403.

## 3. Notifications is still a bare grid

It got `PageShell` and stopped there. Neha's words: *same boring
design, not liking it.* Finding 7 of `work_prompt_47.md` is not done.

- Each section (`Time and leave`, `People`, …) in a `Card` with its
  own heading.
- The matrix through `DataTable` — proper headers, row rhythm, hover,
  aligned columns across every section.
- The Employee / Manager / Mentor / Approver / HR columns line up
  down the whole page. Today they drift.
- A row whose recipient cannot apply shows nothing, not an empty
  cell that looks like an unticked box.
- "Edit template" is a link today in a column of checkboxes. Make it
  a real action, consistently placed.

No behaviour change. Same settings, same saves.

## What NOT to do

- Do not touch Performance settings. Neha is sending his
  requirements for reviewers and multi-rater, and that is its own
  prompt. Guessing the review model means rebuilding the review
  tables later.
- No new settings keys.
- Item 1 and 3 are presentation; **item 2 is behaviour** and gets its
  own commit, with its own tests, so it can be reviewed and reverted
  on its own.

## Gate

`scripts/preflight.sh` before pushing. Under `TZ=UTC`, using
**`venv`, never `.venv`**: ruff, format, mypy, one alembic head, the
backend suite once, frontend lint, build, vitest. Plus the greps from
prompts 36, 46 and 47.

For item 2, the usual breaks: one per test, confirm the right one
goes red, restore, show the MUTATION grep is empty. Then mutmut on
the clearance service alone.

Name every skipped test. No heredocs, no `python -c`.

## Report

- Item 1: confirmation that a saved default template is what the
  payslip job uses, read from the code — and if it is not, say so,
  because that is a bug worth more than the screen.
- Item 2: how department items and company items combine, the
  migration's effect on existing data, and the four tests.
- Item 3: before and after, and that no setting changed.
- Anything you found on these pages that is broken rather than ugly.
