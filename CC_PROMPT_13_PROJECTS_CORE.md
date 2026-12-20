# PACKAGE 13 — PROJECTS PASS 1: HIERARCHY, LAYOUTS, THE SPREADSHEET

Read this whole file before you touch anything.

**Spec:** `PROJECTS_SPEC.md` **N1–N28**, **N35–N39**, **N52 pass 1**,
and **N54**. `DECISIONS.md` **D10, D11, D12**.

**Branch: `feat/projects-13-core`**

**This package must also fill settings box 9 (Projects).** See the
last section.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, then `app/modules/projects/models.py`.

**Two things in that file to check before you build on them:**

1. **`Project` inherits `Base`, not `TenantBase`** (line 26), though it
   has a `company_id`. Confirm it has the RLS policy every tenant
   table needs. If it does not, **that is the first commit of this
   package** and it is a security fix, not a refactor.
2. **`Task` has no `parent_id`** (line 111). It has `position`. The
   two missing hierarchy levels are the heart of Part A.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| `ImportWizard.tsx` | 8 | bulk task and project import |
| `SavedViews` | 1–3 | **every list in this package** |
| `OverrideField.tsx` | 8 | any computed field a user may override |
| The chat from package 7 | done | project Discuss (**D11**) — do not build a second chat |
| The calendar from package 3 | done | the project calendar |
| The library component | 12 | any named-list-with-description here |
| The settings engine | 11 | every configurable behaviour |

---

## PART A — THE TWO MISSING HIERARCHY LEVELS (N1–N8)

Today: project → task. Required: **project → task list → task →
subtask.**

**This touches every task query in the codebase.** Before writing the
migration, grep every place `Task` is queried and list them in your
first reply. A query that forgets to account for subtasks will quietly
return the wrong count on a dashboard, and nobody will notice for
weeks.

- `TaskList` — a named grouping inside a project, ordered
- `Task.parent_id` — a task may have a parent task (subtask)
- **depth is limited and the limit is a setting** (box 9). Enforce it
  server-side; a client-side limit is not a limit
- rolling up: a parent's completion percentage is computed from its
  children when it has any. **Rule 13** — the backend computes it
- deleting a parent: the setting says cascade or orphan-to-parent.
  Default cascade, with a confirmation naming the count

Also in this part: **task start date** and **completion percentage**
(N7, N8).

---

## PART B — PROJECT CREATION (N9–N14)

- from a **template**, or blank
- **strict project** — only named members may log time or see it
- **private / public** within the company
- **groups** — reuse `GroupService` from `app/modules/hr/service.py`,
  do not build a second grouping

**N54 — THE INTERNAL / EXTERNAL FLAGS GO IN THIS PACKAGE.**

In the **first migration**, and enforced in **every query** from the
moment they exist — even though no client can log in until package 15.

A flag added later is a flag that gets forgotten in half the queries.
Add it now, filter on it now, and write the isolation tests now. When
package 15 turns on client login, the filtering is already proven.

---

## PART C — LAYOUTS AND CUSTOM STATUSES (N15–N22)

**Layouts:** drag fields into a layout, name them, mark them
mandatory. A layout applies to a project or a project template.

**Custom statuses:** a company defines its own task statuses, with
colours and an order. The default set is seeded; a company may
replace it.

- a status in use **cannot be deleted** — it can be renamed or
  retired, and retired statuses do not appear on new tasks
- status order drives the Kanban board order (Part E)
- **status transitions are a setting** (box 9): free, or restricted to
  a defined flow

---

## PART D — THE LIST VIEW AS A SPREADSHEET (N28)

This is the part people will judge the module on.

- **inline edit** in the cell
- **Enter commits and moves down** — this exact behaviour, it is what
  makes bulk work fast
- Tab commits and moves right
- Escape cancels the cell
- **add, move and right-click columns**
- **right-click a cell** for its actions
- paste a block from a spreadsheet into a selection
- undo the last change

Every edit is a real API call with real validation. An inline edit
that saves something the form would have rejected is a bug. Use the
same validators both paths.

`SavedViews` supplies the columns (**package 20 extends it further;
use what exists today**).

---

## PART E — KANBAN (N23–N27)

- drag between boards, board order from the custom status order
- drop that violates a restricted transition is **refused with the
  reason**, and the card returns to where it was
- swimlanes by assignee or priority
- card shows what the layout says, not a fixed set

---

## PART F — TASK DETAIL (N35–N39)

- reminders
- **recurring tasks** — the rule, the next occurrence, and what happens
  when one is completed late
- subtasks (Part A)
- comments — **reuse the chat from package 7** (D11)
- **status timeline** — every status change with actor and timestamp,
  read from the audit log, not a second table

---

## PART G — THE PROJECT DASHBOARD (N52 pass 1)

Widgets: open by status, overdue, by assignee, burn-down against the
plan, recent activity.

**Rule 13 with force here.** Every figure comes from the backend. A
dashboard that counts rows in the browser will disagree with the
report screen the first time paging is involved.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a secret
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a count, percentage or roll-up the
  backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

Run `mutmut` as prompt 9 Part G describes, on:

- the completion-percentage roll-up from children to parent
- the depth limit enforcement
- **the internal/external query filter (N54)** — this one is a
  security boundary, treat a surviving mutant as a defect, not a
  judgement call
- the restricted status-transition check

For every surviving mutant: **kill it with a test, or say why it does
not matter.** Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. `Project` has its RLS policy, verified, and the verification is in
   your reply.
2. Task lists and subtasks exist, and **every task query accounts for
   them** — your first reply listed the queries, and each is covered.
3. Depth limit is enforced server-side; exceeding it returns 422.
4. A parent's completion percentage is computed by the backend from
   its children.
5. **N54: internal/external flags are in the first migration and
   filtered in every query, with isolation tests**, even though no
   client can log in yet.
6. A custom status in use cannot be deleted; a restricted transition
   is refused with its reason, on the API and in the Kanban drop.
7. **The spreadsheet view: Enter commits and moves down.** Paste from
   a spreadsheet works. Inline edit and the form run the same
   validators — there is a test.
8. Project Discuss uses the package 7 chat. A grep shows one chat
   implementation.
9. Isolation tests: another tenant's project, task list, task,
   subtask, layout, status and dashboard figure each return **404**.
10. **Settings box 9 is filled** — see below.
11. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOX 9 — PROJECTS (NOT OPTIONAL)

Pages: **Project defaults · Tasks · Billing and rates · Client
portal.** Billing and the client portal pages are filled by packages
14 and 15; this package fills the first two.

At minimum: default project template, who may create a project,
**task statuses and whether companies may define their own**, whether
transitions are restricted, priority levels, subtask depth limit,
dependency rules, what happens to subtasks when a parent is deleted,
recurring task limits.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/projects-13-core`
- **previous package:** 12, `feat/performance-12-methods`. Merged →
  cut from `origin/main`. Not merged → cut from package 12's branch
  and say so
- **next package:** 14 — projects pass 2, the timer and timesheets.
  Built from `ROADMAP.md` and `PROJECTS_SPEC.md` N40–N51, N45a–N45c
- **commits:** four or five — the RLS fix and hierarchy migration,
  project creation and N54, layouts and statuses, the spreadsheet and
  Kanban, task detail and dashboard

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

**N54 is the one to not get wrong.** It looks like dead work — no
client can log in for two more packages, so the flags do nothing
visible and the tests prove something nobody can yet break.

That is exactly why it belongs here. Added in package 15 under time
pressure, it will be filtered in the queries somebody remembers and
missed in the ones they do not, and the first time a client sees
another company's internal milestone, the damage is not a bug report.

Put the flags in the first migration. Filter every query. Write the
isolation tests. Then build the rest.
