# PACKAGE 14 — PROJECTS PASS 2: THE TIMER, TIMESHEETS, UTILIZATION

Read this whole file before you touch anything.

**Spec:** `PROJECTS_SPEC.md` **N40–N51**, **N45a–N45c**.
`DECISIONS.md` as always.

**Branch: `feat/projects-14-time`**

**This package must also fill settings box 8 (Timesheet).** See the
last section.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, then `app/modules/projects/models.py` around
`TimeEntry` (line 192).

**EMS is already ahead of the source material here.** `TimeEntry`
has overtime with a multiplier and a computed amount, and approval
with rejection reasons. The Zoho walkthrough this spec came from has
neither. **Keep both.** Do not simplify toward the source.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| `ImportWizard.tsx` | 8 | bulk timesheet import |
| `SavedViews` | 1–3 | the grid and list views |
| `OverrideField.tsx` | 8 | an approver changing a logged figure |
| The calendar from package 3 | done | the calendar view |
| The settings engine | 11 | every configurable behaviour |

---

## PART A — THE GLOBAL TIMER (N45a, N45b, N45c)

### A1 It needs its own table

**N45a: the running timer gets its own table. Not columns on
`TimeEntry`.**

A half-finished `TimeEntry` would appear in every report, every
approval queue and every utilization figure while it is still
running. The entry is written **when the timer stops**, not before.

`RunningTimer`: one row per user at most, the task, started at,
accumulated seconds, paused at, pause note.

**One running timer per person.** Starting a second one either stops
the first or is refused — that is a setting (box 8). Default: stop the
first and say so.

### A2 Behaviour

- **start** on a task
- **pause with a note** — the note is kept and reaches the entry
- **resume**
- **stop** writes the `TimeEntry`
- **an unstopped timer stops itself at a configurable idle limit**
  and **flags the entry**. The flag is visible to the approver. A
  timer left running overnight must not silently become eight hours of
  billable work
- the timer survives a page reload and a sign-out — it lives on the
  server, not in the browser

---

## PART B — WEEKLY BULK ENTRY (N40–N42)

A **week-by-task grid**: tasks down, the seven days across, hours in
the cell.

- the spreadsheet behaviour from package 13 Part D applies — Enter
  commits and moves down, Tab moves right, paste a block
- row totals and column totals, computed by the backend (**Rule 13**)
- a day over the configured maximum is refused with the limit named
- copy last week's row structure into this week

---

## PART C — GRID AND CALENDAR VIEWS (N43, N44)

- **grid**, grouped by user or by date
- **calendar**, reusing the package 3 calendar
- switching view never loses the filter or the date range

---

## PART D — RESOURCE UTILIZATION (N46, N48)

- **bar chart and heat map**
- **green optimal, red over-allocated**, thresholds are settings
- **drag a task to rebalance** — dragging moves the assignment and the
  figures recompute server-side
- a drag that would breach a limit is refused with the reason, and the
  task returns

Utilization is computed from capacity, which comes from the work week
and the shift. **It must agree with the attendance figures** — if a
person's capacity here and their rostered hours disagree, one of them
is wrong. Say which source you used in your handoff note.

---

## PART E — PLAN VERSUS ACTUAL (N49)

Planned hours against logged hours, per task, per project, per person.
Variance in both directions. Backend-computed.

---

## PART F — THE ISSUES MODULE (N47, N50)

**Issues are tasks with a configurable vocabulary** — severity in
place of priority, reporter in place of owner — **not a second
implementation**.

If you find yourself writing an `Issue` model that duplicates `Task`,
stop. The vocabulary is a configuration over the same records. This
is the same discipline as L48 in payroll: one record, many views.

**Forums** (N51) — reuse the package 7 chat where the shape fits, and
say in the handoff where it did not.

---

## PART G — WHAT CARRIES INTO PAYROLL

**Overtime recorded here is the same overtime that appears in step 3
of the pay run** (L48). Not a copy, not a second table — the same
record, read live.

Before you finish, verify it: log overtime on a timesheet, open the
pay run's step 3, and confirm the entry appears **by itself**, with no
second entry anywhere. Put the result in your handoff note.

If it does not appear, that is a finding for `BLOCKERS.md`, not
something to fix by writing a second table.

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
- **Rule 13** — never display an hour total, variance, utilization
  percentage or overtime amount the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package computes **hours that become money**. Run `mutmut` as
prompt 9 Part G describes, on:

- the timer's accumulated-seconds arithmetic across pause and resume
- the idle auto-stop and its flag
- the overtime multiplier and computed amount
- the utilization percentage against capacity
- the daily and weekly maximum checks

For every surviving mutant: **kill it with a test, or say why it does
not matter.** Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. **The running timer is its own table.** A running timer appears in
   no report, no approval queue and no utilization figure — there is a
   test.
2. Pause with a note, resume, stop. The note reaches the entry.
3. **An idle timer auto-stops at the configured limit and the entry is
   flagged** — there is a test, and the flag is visible to the
   approver.
4. The timer survives a reload and a sign-out.
5. Weekly grid: Enter commits and moves down; paste a block works;
   totals are backend-computed; over-maximum is refused with the limit
   named.
6. Drag-to-rebalance moves the assignment and recomputes server-side;
   a breach is refused with its reason.
7. **Issues are tasks with a vocabulary.** A grep shows one task
   implementation, not two.
8. **Overtime logged here appears in pay run step 3 by itself**, with
   no second entry — verified, and the verification is in the handoff
   note.
9. Isolation tests: another tenant's timer, time entry, utilization
   figure and issue each return **404**.
10. **Settings box 8 is filled** — see below.
11. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOX 8 — TIMESHEET (NOT OPTIONAL)

Pages: **Entry rules · Approval · Billing · Reminders and locking.**

Zero settings exist today. At minimum: entry frequency, minimum
granularity, maximum hours a day and a week, whether future dates are
allowed, how far back entries may be edited, mandatory description,
approval chain and escalation, billable by default, **the timer idle
limit**, what a second start does, overtime from timesheet on or off,
reminder schedule, auto-lock after N days, utilization thresholds.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/projects-14-time`
- **previous package:** 13, `feat/projects-13-core`. Merged → cut
  from `origin/main`. Not merged → cut from package 13's branch and
  say so
- **next package:** 15 — projects pass 3 and the client portal. Built
  from `ROADMAP.md` and `PROJECTS_SPEC.md` N5–N7, D10
- **commits:** four — the timer table and behaviour, the weekly grid
  and views, utilization and plan-versus-actual, issues and forums

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

The shortcut in this package is putting the running timer on
`TimeEntry` as a nullable `stopped_at`. It is fewer lines and it works
in a demo.

It also means every report, every approval queue, every utilization
chart and every payroll read has to remember to exclude rows where
`stopped_at IS NULL` — and the one that forgets turns somebody's
forgotten lunchtime timer into paid overtime.

**N45a exists because of that.** Its own table. The entry is born when
the timer stops.
