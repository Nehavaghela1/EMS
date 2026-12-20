# PACKAGE 22 — SHIFT VIEWS AND THE HR ATTENDANCE REPORT

Read this whole file before you touch anything.

**Spec:** `ONBOARDING_VIEWS_SPEC.md` Parts D and E — **O35–O48**.

**Branch: `feat/time-22-views`**

**This package fills settings boxes 5 (Attendance), 6 (Shift),
7 (Leave) and 13 (Calendar).** See the last section.

---

## READ O47 BEFORE ANYTHING ELSE

> **The attendance report's figures and the pay run's figures must
> come from the same service.**

If this screen and the pay run can disagree, the screen is lying to
HR about money — and HR will act on it, because a report that shows
every employee at once is the screen people trust.

**Your first task in this package, before any UI:**

1. Find the service the pay run uses to resolve a person's attendance
   for a period (packages 5, 8 and 9 touched this).
2. Confirm the report can call the same service.
3. Say in your first reply which service it is, and whether it can.

If it cannot — if the pay run resolves attendance inline, or through a
path the report cannot reuse — **that is a finding for `BLOCKERS.md`
and the first commit of this package is making one service both can
call.** Do not build a second resolver for the report. Two resolvers
is how the disagreement happens.

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`, and package 20's handoff for the shared list
header, the bulk bar, and **column width and freeze** — this package
depends on freeze working.

**Shared components you must reuse, not rebuild:**

| Component | From | Use it for |
|---|---|---|
| The attendance resolver | 5 / 8 / 9 | **the report's figures. O47** |
| Column freeze and width | **20** | the roster grid and the report, both of which scroll wide |
| `SavedViews` | 1–3 | the report and the shift list |
| The calendar from package 3 | done | the monthly view, holidays, working days |
| The shared list header | 20 | every mode's header |
| The settings engine | 11 | thresholds, limits, defaults |
| `OverrideField.tsx` | 8 | an approver changing a resolved figure |

---

## PART A — THE FOUR SHIFT VIEWS (O35–O41)

Four ways to look at **the same data**, switched from one control.

| Mode | What it is for |
|---|---|
| **List** | the plain table — who is on which shift. Sortable, `SavedViews` applies |
| **Timeline (hourly)** | one row per person, hours across the top, shifts as bars — shows overlap and gaps |
| **Calendar (monthly)** | one cell per day, shift codes inside — for planning a month |
| **Roster grid** | people down, days across, one shift code per cell — for assigning and swapping |

**O36.** Switching mode **never loses the filter, the date range or
the selection.** This is the thing that makes four modes useful rather
than four separate screens. Test it explicitly for each pair.

**O37. The night-shift wrap.** A shift crossing midnight is **one
bar, not two.** This is the bug every timeline implementation has, and
it is visible to anyone who looks at a night shift. Write the test
first.

**O38.** The roster grid supports **drag to assign** and **drag to
swap**. A swap goes through the approval rule when the company
requires one; a drag that needs approval shows as pending, not as
done (Rule 14).

**O39. Coverage warnings** visible in timeline and roster modes: an
hour with nobody rostered, a person below minimum rest, a person over
maximum consecutive shifts. Computed by the backend (**Rule 13**).

**O40.** Every mode readable on a narrow screen. Timeline and roster
scroll horizontally **with the first column frozen** — package 20's
freeze.

**O41. Print and export per mode.** The list exports as data; the
calendar and roster export as a sheet a manager can pin up.

Per `SETTINGS_SPEC.md` Part G open question 3, **drag-to-assign
batches until the roster is published** rather than writing
immediately, so a half-finished roster is never live. If Neha has
answered that in `DECISIONS.md` by the time you build, follow her
answer instead.

---

## PART B — THE HR ATTENDANCE REPORT (O42–O48)

**O42.** A **whole-company** report for HR and admin, tabular: every
employee down the side, the period across the top, **one cell per
person per day**.

**O43.** The cell shows the day's state as a compact code with a
colour — present · absent · half day · leave · holiday · week off ·
missed punch · awaiting correction — with the hours on hover.

**O44. Totals both ways.**

- **Row totals, right:** days present, days absent, leave taken,
  loss-of-pay days, total hours, overtime hours
- **Column totals, bottom:** how many people were present that day

All backend-computed (**Rule 13**).

**O45.** Filter by department, location, shift, employment type and
manager. `SavedViews` applies.

**O46.** Clicking a cell opens **that person's day** — punches,
regularization requests, the approval trail — **without leaving the
report.** A drawer, not a navigation.

**O47.** The figures come from the pay run's own service. See the top
of this file. **In your handoff note, state which service, and
include the result of this check:** pick an employee and a finalized
period, read the loss-of-pay days from this report and from the pay
run, and confirm they are the same number.

**O48.** Export the report as it appears, and a **per-person
breakdown** for an audit.

### Performance

A company of 500 people over a month is 15,000 cells. Paginate the
rows, compute the period once server-side rather than per employee,
and say in the handoff what the largest company size you tested was.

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
- **Rule 13** — never display a day state, total, coverage warning or
  loss-of-pay figure the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## MUTATION TESTING

This package displays **the numbers payroll pays on**. Run `mutmut` as
prompt 9 Part G describes, on:

- the day-state resolution (which code a given day gets)
- the row and column total arithmetic
- **the loss-of-pay day count** — a surviving mutant here is a defect
- the night-shift wrap across midnight
- minimum rest and maximum consecutive shift checks

For every surviving mutant: kill it with a test, or say why it does
not matter. Report killed / survived / what you did.

---

## WHAT DONE LOOKS LIKE

1. Your first reply named **the attendance service the pay run uses**,
   and said whether the report can call it. If it could not, making
   one service was your first commit.
2. Four shift modes exist, switched from one control.
3. **Switching mode never loses filter, date range or selection** —
   tested for each pair.
4. **A night shift crossing midnight draws as one bar** — there is a
   test.
5. Drag to assign and drag to swap work; a swap needing approval shows
   as **pending**, not done.
6. Coverage warnings are backend-computed and appear in timeline and
   roster modes.
7. The roster and the report scroll horizontally with **the first
   column frozen**.
8. The report shows every employee, one cell per day, with row and
   column totals, all backend-computed.
9. Clicking a cell opens that person's day **in place**.
10. **O47 verified:** loss-of-pay days for one employee in a finalized
    period read the same from this report and from the pay run. The
    numbers are in the handoff note.
11. The handoff names the largest company size tested.
12. Isolation tests: another tenant's shift, roster, swap, report row
    and day detail each return **404**.
13. **Settings boxes 5, 6, 7 and 13 are filled** — see below.
14. The seven self-checks in `CC_OVERNIGHT_2.md` pass.

---

## SETTINGS BOXES 5, 6, 7 AND 13 (NOT OPTIONAL)

**Box 5 — Attendance.** Existing: the five `attendance.*` work-week
settings. Add: which capture methods are allowed and which mandatory
(web, mobile, biometric, geofence, IP range), grace period for late
arrival, regularizations per month and who approves, what counts as a
half day, late-mark and short-hours penalty rules, missed punch
handling, geofence radius, IP allowlist per location.

**Box 6 — Shift.** Zero today. Add: how far ahead the roster is
published, who may change a published roster, **minimum rest between
shifts**, maximum consecutive shifts, swap rules and approver, night
shift window and allowance trigger, week-off rules per shift, whether
drag-to-assign batches or writes immediately.

**Box 7 — Leave.** Existing: two. Add: accrual frequency and proration
on joining and leaving, negative balance and its limit, carry-forward
cap and expiry, minimum and maximum days per request, notice required,
**the sandwich rule** for holidays and week-offs inside a leave, who
approves at each duration band, encashment eligibility and rate,
holiday calendar per location.

**Box 13 — Calendar.** Zero today. Add: multiple calendars per
location or entity, which event types appear, who may create
company-wide events, birthday and anniversary display — **this
interacts with `privacy.birthday`, so declare the dependency per
S68** — external calendar sync.

Follow **S65–S69**. Record the count and the rejected candidates in
`PACKAGE_LOG.md`.

---

## S1 to S10 — THE STANDING RULES

Read S1 to S10 from `CC_PROMPT_09_PAYROLL_HOME.md` and follow them,
with these substitutions:

- **branch:** `feat/time-22-views`
- **previous package:** 21, `feat/onboarding-21`. Merged → cut from
  `origin/main`. Not merged → cut from package 21's branch and say so
- **next package:** 23 — the remaining settings boxes (1, 2, 10, 11,
  14, 16, 17, 18, 19, 20). Write it yourself from `ROADMAP.md` and
  `SETTINGS_SPEC.md` Part J, as `CC_OVERNIGHT_2.md` describes
- **commits:** four — the shared attendance service work (if needed),
  the four shift modes, the report, settings

**S3a especially**, on resuming after your usage limit renews.

---

## ONE WARNING

Everything in this package is a **view onto numbers that already
exist**. That is what makes it dangerous.

A wrong figure here does not look like a bug. It looks like
information. HR opens the report, sees four loss-of-pay days against
someone who had two, and raises it — or does not, and the person is
paid for two while the report says four, and nobody reconciles it
until an audit.

**The screens are the easy half.** O47 is the package. Do that check
first, put the numbers in your handoff, and if the two paths cannot be
made one, stop and write it in `BLOCKERS.md` rather than shipping a
second resolver that agrees today and drifts next quarter.
