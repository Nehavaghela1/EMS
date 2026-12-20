# ONBOARDING, LIST VIEWS AND TIME SCREENS

Written 2026-12-20 by Claude, from Neha's brief of 20 December.
Items are numbered **O1–O48**. Where this and `DECISIONS.md` disagree,
`DECISIONS.md` wins.

---

## PART A — WHAT EXISTS (verified in the repo, 20 Dec)

**The column chooser is already built.** This matters, because a large
part of the brief is "let admin choose which columns the table shows",
and that exists:

| Piece | Where | State |
|---|---|---|
| `SavedViews` component | `frontend/src/shared/components/SavedViews.tsx`, 545 lines | pick columns, reorder them, set filter conditions, name the view, mark one default, choose who sees it |
| View rules | `savedViewRules.ts`, 130 lines | — |
| Backend | `saved_views` (`platform/models.py:436`) | `columns_json`, `criteria_json`, `is_default`, `visibility`, one default per person per entity |
| Already used on | `EmployeeListPage`, `AssetsPage`, `DepartmentListPage`, `PeopleListPage`, `LeavePage`, `AttendancePage` | 6 screens |

**Activation exists**: `GET /activate/{token}` and `POST /activate` in
`identity/router.py`. One person at a time, from a link.

**Onboarding does not exist.** No module, no candidate record, no
invite flow, no templates. `grep -rn "onboard" app/modules/` returns
nothing.

So: onboarding is a real build; the view work is mostly surfacing and
extending something that already works.

---

## PART B — ONBOARDING (O1–O22)

### B1 Where it lives

**O1.** Onboarding is a **sub-navigation item inside the admin and HR
Employee area**, not a separate top-level module. The brief is
explicit: we are not rebuilding Zoho's product shape, we are putting
onboarding inside employees where it belongs.

**O2.** Its pages: **Candidates · Invites · Templates · Tasks**.
Four pages, so a sub-nav appears.

**O3.** Employee, manager, HR and admin see different things here.
Employee sees nothing. Manager sees only the candidates joining their
own team, read-only unless permitted. HR and admin see everything they
are scoped to.

### B2 The candidate record

**O4.** A **candidate** is a person who has been offered a place but
is not yet an employee. Separate record, separate table, its own RLS
policy like everything else.

**O5.** Candidate status, in order: `draft` → `invited` →
`details submitted` → `documents verified` → `converted to employee`.
A candidate may also be `withdrawn` at any point, with a reason.

**O6.** Converting a candidate to an employee is **one action** that
creates the employee record from the candidate's own data. No
re-typing. The candidate record is kept and linked, so onboarding
history survives.

**O7.** Conversion is **atomic** — the employee, their user account,
their activation and their onboarding tasks are created in one
transaction or none of them are.

**O8.** A candidate who does not join is never half-converted. There
is no state where an employee exists without their onboarding record.

### B3 Invites — the heart of the brief

**O9.** **Mass invite.** Select many candidates, invite them all in one
action. Bulk is the normal case here, not an extra.

**O10.** Select-all respects the current filter. Selecting 5 of 500
filtered rows and pressing invite invites 5, and the confirmation says
5, not 500.

**O11.** **Re-invite** resends to a candidate who has not responded.
It issues a fresh token and invalidates the old one. The screen shows
how many times someone has been invited and when the last one went.

**O12.** The result of a bulk invite is a **per-row outcome**, not one
toast. Sent, failed with the reason, skipped because already active.
A partial failure is shown as a partial failure.

**O13.** Invites never expose a token in a log, an export, or a URL
parameter. The existing activation flow's rules apply unchanged.

**O14.** An invite can be **scheduled** — send on the day before
joining rather than now. A scheduled invite can be cancelled.

### B4 Templates

**O15.** The **invite email template** is editable here, in the
Onboarding area, not hidden in a different settings page. Subject and
body, with named placeholders for candidate name, company, joining
date, role, activation link and sender.

**O16.** A placeholder that does not resolve renders empty, never as
the raw token.

**O17.** Several named templates. One marked default. A template may
be assigned to a department, location or employment type through the
existing override engine, not a new mechanism.

**O18.** **Preview with real data** before sending — pick a candidate,
see the exact message they will get.

**O19.** The **onboarding task template** lives here too: a checklist
of tasks created automatically when a candidate is invited or
converted, each with an owner by role, a due offset from the joining
date, and whether it blocks conversion.

### B5 The rest

**O20.** **Search** across candidates by name, email, department,
status and joining date, from the list header. Not a separate screen.

**O21.** Document checklist per candidate: which documents are
required, uploaded, verified or rejected with a reason. Mandatory
documents can block conversion if the company's setting says so
(`SETTINGS_SPEC.md` box 3).

**O22.** Every invite, re-invite, conversion and withdrawal writes an
audit entry, in the same commit as the change.

---

## PART C — LIST VIEWS EVERYWHERE (O23–O34)

### C1 Use what is built

**O23.** `SavedViews` already does what the brief asks: click Edit,
choose which fields show in the table, reorder them, save the view,
share it. **Do not build a second column chooser.** Extend this one.

**O24.** Put it on **every list screen in the product**, not the six
it is on today. Candidates, payroll runs, projects, tasks,
timesheets, performance cycles, letters, reimbursements, approvals,
assets, holidays, shifts — every table a person looks at more than
once.

**O25.** A list screen that cannot sensibly take a saved view says so
in the handoff note with the reason. Silence is not an answer.

### C2 Make it findable

**O26.** The control is a **named view selector with an Edit link
beside it**, in the list header, in the same place on every screen.
Today it is easy to miss; that is the actual complaint.

**O27.** The selector shows the current view's name, and a marker when
the view has unsaved changes.

**O28.** Next to it: the row-scope selector where one applies — "My
data", "My team", "All data" — driven by the person's permissions,
never showing a scope they cannot use.

### C3 Extend it

**O29.** **Column width and freeze.** A person may widen a column and
freeze the first one or two so names stay visible while scrolling
right. Stored with the view.

**O30.** **Row density** — comfortable or compact — stored with the
view.

**O31.** **Export the current view**: exactly the columns and filter
on screen, nothing more. An export that quietly returns different
columns than the table is a bug.

**O32.** **Bulk actions bar** above the grid whenever rows are
selected, with the count, and actions the person's permissions allow.
Same component everywhere.

**O33.** Admin may set a **company default view** for an entity, which
is what a person sees before they make their own. The existing
`visibility` field already supports this shape.

**O34.** Sensitive columns (bank, PAN, Aadhaar) obey the masking
rules whether they are in a view, an export, or neither. A saved view
never becomes a way around masking.

---

## PART D — SHIFT VIEW MODES (O35–O41)

**O35.** The shift screen gets **four ways to look at the same data**,
switchable from one control, each keeping the current filter and date
range:

| Mode | What it is for |
|---|---|
| **List** | the plain table — who is on which shift, sortable, saved views apply |
| **Timeline (hourly)** | one row per person, hours across the top, shift blocks drawn as bars — the view that shows overlap and gaps |
| **Calendar (monthly)** | one cell per day, shift codes inside — the view for planning a month |
| **Roster grid** | people down, days across, one shift code per cell — the view for assigning and swapping |

**O36.** Switching mode never loses the filter, the date range or the
selection.

**O37.** The timeline shows the **night-shift wrap** correctly — a
shift crossing midnight is one bar, not two.

**O38.** The roster grid supports **drag to assign** and **drag to
swap**, with the swap going through the approval rule if the company
requires one.

**O39.** Coverage warnings are visible in timeline and roster modes:
an hour with nobody rostered, or a person below minimum rest.

**O40.** Every mode is readable on a narrow screen. The timeline and
roster scroll horizontally with the first column frozen (O29).

**O41.** Print and export per mode: the list exports as data, the
calendar and roster as a sheet a manager can pin up.

---

## PART E — HR ATTENDANCE REPORT (O42–O48)

**O42.** A **whole-company attendance report** screen for HR and
admin, tabular: every employee down the side, the period across the
top, one cell per person per day.

**O43.** Cell shows the day's state — present, absent, half day,
leave, holiday, week off, missed punch, awaiting correction — as a
compact code with a colour, and the hours on hover.

**O44.** Row totals at the right: days present, days absent, leave
taken, loss-of-pay days, total hours, overtime hours. Column totals at
the bottom: how many people were present that day.

**O45.** Filter by department, location, shift, employment type and
manager. Saved views apply (O24).

**O46.** Clicking a cell opens that person's day — punches,
regularization requests, the approval trail — without leaving the
report.

**O47.** **This report is what payroll reads.** The numbers here and
the numbers the pay run uses must be the same numbers, from the same
service. Rule 13 — never display a figure the backend did not
compute — applies with force: if this screen and the pay run disagree,
one of them is lying to HR about money.

**O48.** Export the report as it appears, and a per-person breakdown
for an audit.

---

## PART F — HOW THIS SPLITS INTO PACKAGES

| Package | Parts | Note |
|---|---|---|
| **21 — Onboarding and invites** | B (O1–O22) | New module. Candidate record, mass invite, re-invite, templates, task checklist. Backend and frontend. |
| **22 — Lists and views everywhere** | C (O23–O34) | Mostly extension of `SavedViews`. Touches many screens, so its own PR. |
| **23 — Shift views and the attendance report** | D (O35–O41), E (O42–O48) | Time and attendance screens. O47 means the attendance figures must come from the same service payroll uses — check that before building the screen. |

Order: 22 first (it makes every other list better and is the smallest),
then 21, then 23. All three come after packages 8 to 16.

---

## PART G — NOT DECIDED

1. **Does a candidate get portal access before joining**, and how far
   ahead? `SETTINGS_SPEC.md` box 3 has the setting; the default is the
   question. Provisional: 7 days before the joining date.
2. **Can a manager invite**, or only HR and admin? Provisional: HR and
   admin only, with a permission key so a company can widen it.
3. **Whether the roster grid's drag-to-assign writes immediately** or
   batches until the roster is published. Provisional: batches, so a
   half-finished roster is never live.
