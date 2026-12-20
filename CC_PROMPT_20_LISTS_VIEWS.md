# PACKAGE 20 — LISTS AND VIEWS EVERYWHERE

Read this whole file before you touch anything.

**Spec:** `ONBOARDING_VIEWS_SPEC.md` Part C — **O23–O34**, with
Part A for what already exists.

**Branch: `feat/views-20-lists`**

This is the smallest of the remaining packages and it improves every
screen in the product, which is why it comes before 21 and 22.

---

## READ THIS FIRST — MOST OF IT IS BUILT

Neha's brief was "let the admin choose which columns the table shows".
**That exists.** Verify it before writing anything:

| Piece | Where | What it does |
|---|---|---|
| `SavedViews` | `frontend/src/shared/components/SavedViews.tsx`, 545 lines | pick columns, reorder them, set filter conditions, name the view, mark one default, choose who sees it |
| View rules | `savedViewRules.ts`, 130 lines | — |
| Backend | `saved_views` (`platform/models.py:436`) | `columns_json`, `criteria_json`, `is_default`, `visibility`; one default per person per entity |
| Tests | `SavedViews.test.tsx` | — |

**Already live on six screens:** `EmployeeListPage`, `AssetsPage`,
`DepartmentListPage`, `PeopleListPage`, `LeavePage`, `AttendancePage`.

**O23 — do not build a second column chooser.** Extend this one. If
you find yourself writing a `ColumnPicker.tsx`, stop.

So this package is three things: **put it everywhere, make it
findable, and extend it.**

---

## PART A — PUT IT EVERYWHERE (O24, O25)

**O24.** Every list screen in the product, not the six it is on today.
At minimum:

payroll runs · payroll adjustments · bonuses · recoveries · holds ·
reimbursements · letters · projects · tasks · task lists · issues ·
timesheets · time entries · performance cycles · reviews · goals ·
KRAs · skills · feedback · approvals · audit log · shifts · roster ·
holidays · optional holidays · groups · locations · designations ·
grades · employment types · clearance items · candidates (package 21)

**Start by listing every list screen in the repo in your first
reply.** Grep for the table or grid component. Then work the list.

**O25.** A screen that cannot sensibly take a saved view goes in the
handoff note **with the reason**. Silence is not an answer. A screen
you simply did not reach also goes there, named.

---

## PART B — MAKE IT FINDABLE (O26–O28)

This is the actual complaint. The feature exists and people cannot
find it.

**O26.** The control is a **named view selector with an Edit link
beside it**, in the list header, **in the same place on every
screen**. Not in an overflow menu on one screen and a toolbar on
another.

**O27.** The selector shows the current view's name, and a marker when
the view has **unsaved changes** — so a person who reordered columns
knows they have not been saved.

**O28.** Beside it, the **row-scope selector** where one applies — My
data · My team · All data — driven by permissions, **never showing a
scope the person cannot use** (Rule 14). The nav scopes from package
17 are the same concept; use the same vocabulary so the product reads
consistently.

Build this header as **one shared component** used by every list. If
each screen assembles its own header, they will drift within a month.

---

## PART C — EXTEND IT (O29–O34)

**O29. Column width and freeze.** Widen a column; freeze the first one
or two so names stay visible while scrolling right. Stored with the
view. This is what makes a wide table usable, and the shift roster and
attendance report in package 22 depend on it.

**O30. Row density** — comfortable or compact. Stored with the view.

**O31. Export the current view** — exactly the columns and filter on
screen, nothing more.

> An export that quietly returns different columns than the table is a
> bug, and it is the most common one in this area.

There is a test: build a view with three of ten columns and a filter,
export it, and assert the file has three columns and the filtered
rows.

**O32. Bulk actions bar** above the grid whenever rows are selected,
showing the count and the actions this person's permissions allow.
**One shared component**, used everywhere.

Select-all respects the current filter. Selecting all of 50 filtered
rows out of 5,000 acts on 50, and the confirmation says 50. Package 21
depends on this for mass invite — get it right here.

**O33. Company default view.** An admin sets what a person sees before
they make their own. The existing `visibility` field already supports
this shape; check it before adding anything.

**O34. Masking is not negotiable.** Sensitive columns — bank, PAN,
Aadhaar — obey the masking rules whether they are in a view, in an
export, or neither.

> A saved view never becomes a way around masking.

There is a test: put a masked column in a view, export it, and assert
the export is masked.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret; **never unmask through a view or an
  export**
- **Rule 13** — totals and counts in a list come from the backend
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- design-system primitives only, no inline styles
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- **the masking filter applied to view columns and exports** — a
  surviving mutant here is a defect, not a judgement call
- the select-all-respects-filter logic
- the view visibility resolution (who may see a shared view)

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Your first reply listed **every list screen in the repo**.
2. `SavedViews` is on all of them, or the exception is named in the
   handoff **with a reason**.
3. **A grep shows one column chooser**, not two.
4. The view selector and Edit link are in **the same place on every
   screen**, built from one shared header component.
5. The selector shows unsaved changes.
6. The row-scope selector never offers a scope the person cannot use.
7. Column width and freeze work and are stored with the view.
8. **Export returns exactly the view's columns and filter** — there
   is the test described in O31.
9. **A masked column stays masked in an export** — there is the test
   described in O34.
10. Bulk actions bar is one shared component; **select-all respects
    the filter** and the confirmation says the real count.
11. Isolation tests: another tenant's saved view returns **404**, and
    a shared view is not visible across tenants.
12. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/views-20-lists`
- **previous package:** 19, `feat/settings-19-support-templates`.
  Merged → cut from `origin/main`. Not merged → cut from package 19's
  branch and say so
- **next package:** 21 — onboarding and invites. Built from
  `ROADMAP.md` and `ONBOARDING_VIEWS_SPEC.md` Part B (O1–O22)
- **commits:** three or four — the shared list header and bulk bar,
  the extensions (width, freeze, density, export), rolling it out
  across screens, masking and tests

**S3a especially**, on resuming after your usage limit renews.

---

## YOUR HANDOFF NOTE MUST SAY

- the name and props of the shared list header component
- the name and props of the shared bulk actions bar
- how a new screen opts into saved views in one line

Package 21 builds a new list screen on day one. If your handoff does
not tell it how, it will build a seventh variation.

---

## ONE WARNING

This package touches thirty screens. That is thirty chances to break
something that was working.

**The risk is not the new code — it is the screens you half-convert.**
A list that gets the new header but keeps its own filter state, or
gets saved views but not the bulk bar, is worse than one left alone:
it looks converted, so nobody checks it again.

Convert a screen completely or leave it, name the ones you left, and
open every converted screen in a browser before pushing. The self-check
in `CC_OVERNIGHT_2.md` requires it; in this package it is the whole
job.
