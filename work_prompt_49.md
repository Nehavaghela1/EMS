# work_prompt_49 — The employee profile, and the screens that are missing

Branch: `feat/49-profile-and-missing-screens`, from `main`.
Commit in 3 or 4 logical parts, push, open a PR.
Never merge, never push to main.

**Uses the design system from prompt 46.** If 46 has not merged,
stop and say so — building this twice is waste.

## Why this exists

An audit of 400 backend routes on 16 Dec 2026 found **87 with no
reference anywhere in `frontend/src`**. The backend keeps getting
built and the screen keeps not getting built, so finished features
look missing.

The count is approximate: the frontend builds some URLs from pieces,
so a few are false alarms. **Verify each one before you build it** —
a screen for a route that already has one is waste, and saying "I
built it" when it existed is worse.

## Part A — the employee profile, tabbed

Today the data is scattered. The model has **208 fields** plus
separate tables for Address, Emergency Contact, Skills, Education,
Experience, Career Events, Contacts and Custom Fields. Almost
nothing new is needed in the backend. It needs one page.

Build **one profile page, tabbed**, that works for "me" and for
"an employee I am allowed to see":

```
Profile    the fields, in their sections
Job        department, designation, grade, employment type,
           manager, location, dates
Contact    addresses, phones, emails, emergency contacts
Career     career history, promotions, transfers, verification
Leave      balances and recent requests
Attendance this month
Pay        salary (only with the permission), payslips, bank account
Documents  letters and files
```

Rules:

1. **Permission decides every tab.** A tab the viewer may not open is
   not rendered — not greyed out, not empty. Use `useCan` and the
   existing keys. Reading my own record and reading someone else's
   are different: the page must behave correctly for both.
2. **Sections and field visibility come from the existing settings.**
   `EmployeeFieldSetting`, `EmployeeFieldSection` and
   `EmployeeCustomField` already decide what is shown, what is
   mandatory and what is custom (WP25). The page obeys them rather
   than hardcoding a field list.
3. **Empty is not a dash.** A field with no value shows nothing, or
   an "Add" affordance where the viewer may edit. A section with no
   rows shows `EmptyState` with the action that fills it. Never a
   page of `-` characters and "No rows found" — that reads as broken
   software, which is the single worst thing about the reference
   screens Neha has been looking at.
4. **No decorative cover photo.** It costs a quarter of the screen
   and carries no information. A compact header: avatar, name, code,
   role, department, and the actions the viewer may take.
5. The page must work at a narrow width, and every tab must be
   reachable by keyboard.

## Part B — celebrations, which is already built

WP42 shipped `share_birthday`, `share_anniversary`, the two privacy
settings for who may see them, and `GET /people/celebrations`.
**There is no frontend at all.**

Build it:

- A celebrations card — upcoming birthdays and work anniversaries,
  respecting both privacy settings and the viewer's permission.
- Put it where people will see it: the dashboard, not a page nobody
  opens.
- The two privacy toggles go on My account, so a person can turn
  their own off.

This is the cheapest visible win available. Do it first.

## Part C — the missing screens, in priority order

Verify each route is genuinely unreachable, then build. **Do not
build all of these in this package** — do Group 1, list what you
confirmed for the rest, and stop.

### Group 1, this package: performance can't actually be done

Eleven routes, and together they are the whole appraisal flow. A
company can create a cycle today and then nobody can complete a
review. That is a feature that looks finished and is not.

```
POST /performance/goals/{goal_id}/self-review
POST /performance/goals/{id}/send-for-approval
PUT  /performance/goals/{id}/progress
GET  /performance/goals/{id}/history
GET  /performance/cycles/{id}/participants
GET  /performance/cycles/{id}/answers/{employee_id}
POST /performance/cycles/{id}/answers
POST /performance/reviews/{id}/reopen
GET  /performance/pips/{pip_id}/check-ins
POST /performance/pips/{pip_id}/evaluate
POST /performance/pips/{pip_id}/extend
POST /performance/summary/{employee_id}
```

Build the screens an employee and a manager need to run a cycle end
to end: see my goals, update progress, write my self-review, answer
the questions, submit; as a manager, see my team's, review, submit;
PIP check-ins and evaluation.

**Test it as a journey, not as screens.** One test that walks a cycle
from open to both reviews submitted to summary, as two different
users. Screens that each work alone and do not join up are the thing
to avoid here.

### Group 2, confirm only — report, do not build

```
payroll    payment file, mark payments, send payslips,
           lock/unlock attendance on a run, release a hold,
           cancel a raise, withdraw a reimbursement,
           salary history, F&F settlement PDF, PF settings
hr         my contacts, privacy, career history, attrition report,
           department tree, designations/grades/employment types CRUD,
           terminate, withdraw resignation, cancel letter,
           unverify education or experience
platform   rate sources and rate drafts — the whole statutory
           rate-update workflow
time_leave take an optional holiday, assign a shift to a department,
           attendance penalties
```

For each: confirmed unreachable, or already reachable and how. That
list becomes prompt 51.

## What NOT to do

- No backend, except where a screen genuinely needs a field the API
  does not return. Say which, and why, before adding it.
- No new features. Every screen here is for something already built.
- Do not touch the Settings pages — 46 and 47 own those.
- Do not build Group 2.

## Gate

Under `TZ=UTC`, once at the end, using **`venv`, never `.venv`**:

- `npm run lint`, `npm run build`, `npx vitest run`
- the backend suite once, if you touched anything under `app/`
- the gate greps from `work_prompt_36.md` and `work_prompt_46.md`

Tests: one per screen that it renders and its main action works, plus
the end-to-end performance-cycle journey. Break each, confirm the
right test goes red, restore, show the MUTATION grep is empty.

Name every skipped test. No heredocs, no `python -c`.

## Report

- The profile page: which tabs, which permission gates each.
- Celebrations: where it appears and who can see what.
- Group 1: the journey test, and what a user can now do that they
  could not before.
- Group 2: the verified list, each marked reachable or not.
- Any route in the audit that turned out to be a false alarm.
