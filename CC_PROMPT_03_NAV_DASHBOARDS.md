# Claude Code — Package 3: Scope navbars and role dashboards

Branch: `feat/ui-03-nav-dashboards`
Cut from `main` **after package 2 has merged**.

This is the structural change. Everything else in the rebuild hangs off it.

---

## 1. The rule

Every module splits into three scopes: **My Space · Team · Organization**.

Each scope has **its own sub-navbar items**. This is the part that is wrong
today — Home shows the same items under Team as under My Space, so Team
shows the user their own calendar and their own dashboard. That is the bug.

Scope maps onto `PermissionScope` which already exists in
`frontend/src/app/useCan.ts`: `own < team < department < location < company`.

- **My Space** → `own`
- **Team** → `team` or `department`
- **Organization** → `company`

A scope tab the user has no grant for is **not rendered**. Not disabled —
absent (Rule A1, package 1).

---

## 2. The sub-navbar table

Build exactly this. Items the module does not have yet are listed so the
navbar is right now and the page arrives later — render only the items whose
route exists, and say in your reply which you left out.

| Module | My Space | Team | Organization |
|---|---|---|---|
| **Home** | Overview · Dashboard · Calendar | Team overview · Team calendar · Approvals · Department dashboard | Org dashboard · Announcements · Org calendar |
| **Employees** | My profile · My documents · My requests | My team · Team documents · Probation due | Directory · Insights · HR Process · Delegation · Onboarding · Offboarding · Groups |
| **Leave** | Apply · My leave · My balance · My requests | Team on leave · Approvals · Team balances | Leave summary · Holidays · Leave reports |
| **Attendance** | My attendance · My shift · Regularize | Team attendance · Approvals · Team roster | Company attendance · Shifts · Rotation · Penalties |
| **Payroll** | My payslips · My reimbursements · My tax declarations | Team raises · Team reimbursements | Structures · Pay run · Inputs · Statements · F&F |
| **Performance** | My goals · My appraisal · My feedback | Team goals · Reviews waiting · My ratings to give · Team summary | Cycles · Appraisal cycle · PIP · Separation · Summaries |
| **Timesheet** | My timesheet · My jobs · Submit | Team timesheets · Approvals · Utilization | All timesheets · Billable split · Payroll export |
| **Assets** | My assets · Request an asset · Return | Team assets · Assign · Approvals | Register · Categories · Assignments · Damage · Depreciation |
| **Projects** | My projects · My tasks · My time | Team projects · Team allocation | All projects · Clients · Billing · Reports |

### How to build it

One config file, `frontend/src/app/moduleNav.ts`, shaped like the existing
`settingsNav.ts`. Each item carries its route, its label, and its
permission key plus level and scope — the same shape `ROUTE_ACCESS` uses, so
the two stay in step.

One component renders the scope tabs and the sub-navbar from that config.
Do not hand-write a navbar per module.

---

## 3. Four dashboards, not one

Neha's requirement, stated plainly: a thing not meant for an employee must
never appear on their dashboard. Four audiences, four designs — not one
design with pieces hidden.

### 3.1 Employee dashboard

Their own working day, nothing about anyone else.

- Leave balance by type
- Today's attendance and this week's shift
- My goals, with progress
- My pending requests and their status
- Latest payslip
- Team calendar — who is out
- Birthdays and work anniversaries this week

**Customizable**, per Neha's choice between the three designs he was shown.
The layout: clock card small, a card beside it, the numbers in one row of
small cards, everything else below. Cards can be shown, hidden and
reordered, and the arrangement persists per user.

Store the arrangement in a `dashboard_layouts` table keyed by user and
dashboard type — not in browser storage. It must survive a new device.

When this dashboard is in use, remove the separate "My Space" option from
that page; the dashboard *is* My Space.

### 3.2 Manager dashboard

Their team. Scope `team` or `department`, never `company`.

- Who is in, who is out, today
- Approvals waiting on them, **actioned inline** (Rule A7 — approve, reject
  and view without leaving the page)
- Team goal progress
- Team appraisal state — who has submitted, who is pending
- Probation and review dates in the next 30 days
- Team attendance exceptions this month

### 3.3 HR dashboard

The process. What HR sees is whatever the owner granted — Rule A1 decides,
never the role name.

- Onboarding in flight
- Offboarding and the clearance queue
- Open approvals across the company
- Payroll run state
- Documents expiring
- Headcount movement: joined, left, net

### 3.4 Owner dashboard

The organization, across every location and business unit.

- Headcount by location, department, employment type
- Payroll cost this month against last
- Payroll run status
- Cycle completion
- Attrition
- Open positions

Remove the greeting from the Organization scope — Neha's words. If a
greeting is wanted it belongs on the first page, not here.

---

## 4. Approvals are actioned where they are shown

Today Home's approvals card redirects to another page. That is the
complaint. Every pending item — leave, attendance, regularization, goal,
reimbursement, clearance — gets Approve, Reject and View **on the card**.

Rejection takes a reason, and the reason reaches the requester.

Build one `<ApprovalCard>` that takes a type and an id, and reuse it on
every dashboard. Do not write six variants.

---

## 5. The calendar

One component, used on My Space, Team and Organization, and on both the
admin and the employee side.

- Proper square grid, not the cramped one there now
- Weekly and monthly views
- Every day clickable
- On any date — past, today or future — add a **note, task or reminder**,
  with a time
- A reminder **fires at the date and time set**. Not on page load, not at
  next login. A popup appears while the user is in the app, and the reminder
  survives a refresh.
- Covers meetings, deadlines, birthdays, work anniversaries, tasks, notes

Backend: a `calendar_events` table — `owner_user_id`, `title`, `notes`,
`event_date`, `event_time` nullable, `kind`, `remind_at` nullable,
`reminded_at` nullable. `TenantBase` and RLS in the same migration.

Firing: a Celery beat task sweeps for `remind_at <= now()` and
`reminded_at IS NULL`, marks them and pushes a notification. Do not poll
from the browser on an interval as the only mechanism — the reminder must
fire for a user who reloaded the page five minutes earlier.

---

## 6. Permission rendering

- A scope tab with no grant: absent.
- A sub-navbar item whose route the user cannot open: absent.
- A dashboard card the user cannot see the data for: absent, not empty.

Use `useCan` and `<Can>` from package 1. No `user.role` branching.

---

## 7. Tests

1. Scope tabs: a user with `own` only sees My Space; no Team tab in the DOM.
2. A user with `team` sees My Space and Team; no Organization tab.
3. Sub-navbar items differ between scopes — assert Team's items are not My
   Space's items. This is the bug being fixed; test it directly.
4. A sub-navbar item whose `ROUTE_ACCESS` rule the user fails is absent.
5. Employee dashboard shows none of the manager-only cards for an employee.
6. Manager dashboard queries at `team` scope — assert no company-wide call
   is made.
7. Dashboard layout persists: save an arrangement, reload with a fresh
   client, the arrangement returns.
8. `ApprovalCard` approve and reject work without navigation — assert the
   route did not change.
9. Reject requires a reason; an empty reason is refused.
10. Calendar: create a reminder for a past `remind_at`, run the sweep, it
    fires once and `reminded_at` is set; run the sweep again, it does not
    fire twice.
11. Calendar event from another company returns **404**.
12. RLS on `calendar_events` and `dashboard_layouts`.

---

## 8. Gates

`scripts/preflight.sh`, once, at the end. `TZ=UTC` only. `venv`, never
`.venv`.

Note for this branch only: its subject includes date and time handling, so
a targeted non-UTC run of **just the calendar test files** is allowed in
addition. Not the whole suite.

---

## 9. Rules

1. Three commits: nav config, dashboards, calendar. One pull request.
2. One migration for `calendar_events` and `dashboard_layouts`, with RLS.
3. No heredocs. No `python -c`.
4. No `git checkout`, `switch`, `restore`, `reset`, `stash`.
5. Do not push until the full suite has passed in front of you.
6. Never merge.

---

## 10. Reply with

1. Which sub-navbar items you left out because the route does not exist yet.
2. Where the dashboard layout is stored, and proof it survives a new device.
3. How the reminder fires, and what stops it firing twice.
4. Any dashboard card you could not build because the data is not there.
   Name it.
5. Any skipped test, by name.
6. The final line of preflight.

Stop and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/ui-03-nav-dashboards`**

The package before this one is on branch **`feat/ui-02-sweeps`**.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `feat/ui-02-sweeps` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep ui-02-sweeps`
2. **If it is merged** — cut `feat/ui-03-nav-dashboards` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/ui-03-nav-dashboards` from `feat/ui-02-sweeps`
   instead, and say so in your reply so the stack is on record.
4. Never cut from a branch that is behind the one before it, and never
   rebase a branch that something else is stacked on. If a rebase looks
   necessary, **stop and say so** instead of doing it.

Create the branch without `git checkout`, `switch`, `restore`, `reset` or
`stash`, as package 1 did.

## S2. Finish the job — do not stop at the first obstacle

Carry this package through to a **green full suite**, then push. Do not
hand back a half-finished branch because a step was awkward.

**Local database problems are yours to fix, not Neha's.** Specifically,
you are authorised to:

- Drop and recreate the **test** database `ems_pro_test`
- Run `alembic upgrade head` on the dev database
- Re-stamp a database whose alembic revision disagrees with its tables

These are throwaway local databases. Recreating them is routine. Do it and
carry on; do not ask permission for these.

**You are still never authorised to:** touch `.env`, print or log a
secret, run `git checkout` / `switch` / `restore` / `reset` / `stash`,
force-push, or merge anything.

If a genuine blocker remains after you have tried — something that needs a
decision only Neha can make — say exactly what it is, what you tried, and
what you need. One clear question, not a list.

## S3. Push when green

1. Run the full gate once: `scripts/preflight.sh` (which includes
   `TZ=UTC venv/bin/pytest -q -rs`).
2. **Only when it is green**, push the branch:
   `git push -u origin feat/ui-03-nav-dashboards`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**Package 5 (CC_PROMPT_05_PAYROLL.md)**

Neha starts that in a **new conversation**. You do not start it yourself.

## S5. Commit count

Two or three commits is the guide, not a rule. If the work genuinely has
four natural parts, four commits is fine — say why in your reply. One pull
request either way.

## S6. One full run. Do not re-run the suite to chase a failure.

The backend suite is **3,371 tests and takes about 19 minutes**. CI takes
about 22 for the same reason. Re-running it to see whether a failure goes
away costs 19 minutes and proves nothing.

Run it **once**. If it comes back with a small number of failures, work out
whether they are yours **before** doing anything else:

```
git diff --stat main..HEAD -- app alembic tests
```

**If that is empty, the failure is not yours.** A frontend-only branch
cannot break a backend test.

Then, in this order — none of these costs more than a minute:

1. Run the failing file alone. If it passes, the failure is order- or
   state-dependent, not a real break.
2. Run the failing file after the files that precede it. If it passes, the
   same conclusion.
3. Recreate `ems_pro_test` and run the failing file again.

If all three pass, **record the failure by name in your reply, say what you
ruled out, and push.** Do not re-run the full suite.

### Known pre-existing flake — do not chase it

`tests/integration/test_config_effects_attendance.py::test_locale_date_format`
failing with:

> No EPF rate is in force on 2026-11-01; ask the platform administrator to
> add it.

`tests/rules/test_5_4_payroll_runs.py` is marked `committed_rates`: it
**commits** its own platform rate rows and closes open ones by setting
`effective_to`. Committed rows are not rolled back, so they survive into
every later test in the session and into later runs against the same
database. A later test that needs an EPF rate in force for November 2026
then finds none.

This is a pre-existing test-isolation defect. Treat it as not yours unless
your branch changes payroll or statutory rates. Name it in your reply and
move on.

## S7. Database work the agent owns

Recreating `ems_pro_test` is routine — do it without asking.

**The dev database is different.** It may hold tables from unmerged feature
branches, and dropping it destroys work that exists nowhere else. Never
drop the dev database. If `alembic check` reports drift that comes from an
unmerged branch's tables, point alembic at the freshly recreated test
database and run the gate there instead. Say in your reply that you did so
and why.

## S8. Leave a handoff note, then compact

The next package runs in a **fresh conversation** with none of this
context. Before you finish, append a short entry to `PACKAGE_LOG.md` in
the repo root (create it if it does not exist).

Keep it under 20 lines. It is a note for the next agent, not a report for
Neha — she already has your reply.

```
## Package <n> — <name>
Branch: <branch>            Cut from: <main | previous branch>
Status: pushed green | pushed with known flake | stopped
Commits: <hash> <one line> (one per commit)
Suite: <final line of the run>

New shared code others must use, not rebuild:
- <path> — <one line on what it does>

Decisions the next package inherits:
- <one line each>

Known problems left open:
- <one line each, or "none">
```

Rules for the entry:

- **Name every shared component you added**, with its path. Package 1 added
  `Can.tsx` and `useCanEdit.ts`; package 2 adds `SavedViews`. The next
  agent must find these rather than build a second one.
- Record a decision only where the next package would otherwise guess
  differently.
- Never write a secret, a URL with credentials, or a database password.
- Do not restate the prompt. The next agent reads its own prompt file.

Commit `PACKAGE_LOG.md` with your last commit on the branch.

Then run `/compact` so the conversation does not carry the whole build into
whatever comes next.

## S9. Never stop to ask. Write it down and keep going.

Neha may be asleep or away. A question that waits for her costs a night.

**First: do not raise a blocker you can settle yourself.** Anything in the
code, in this prompt file, in `UI_REBUILD_SPEC.md` or `PERFORMANCE_SPEC.md`
is yours to read. A local database, a flaky pre-existing test, a test whose
fake user needs grants, a lint or type error in your own work — all yours.

When you genuinely cannot settle it, append to `BLOCKERS.md` in the repo
root (create it if missing), in exactly this format:

```
## B<n> — <package> — <one-line question>
Raised: <date>
Blocking: <what cannot be finished without an answer>
Tried: <what you read or ran to answer it yourself>
Options:
  A. <option> → <consequence>
  B. <option> → <consequence>
Chose: <A or B> — PROVISIONAL
Reason: <one line>
Undo: <exactly how to reverse this if Neha picks the other one>
Status: OPEN
```

Then decide which kind it is:

**Reversible** — a naming choice, a layout, which of two permission keys
fits, where a setting lives. **Take the most reasonable reading, mark it
PROVISIONAL, and carry on.** Do not pause. The `Undo:` line is what makes
this safe, so write it properly: name the files and what to change back.

**Irreversible, or expensive to undo** — a migration that drops or renames
a column, deleting data, anything that changes another package's shape.
Do **not** guess. Write `Chose: none — STOPPED`, finish whatever else in
the package does not depend on it, push what is green, and move to the next
package.

Never stop the whole run for one blocker. Stop only the part that cannot
proceed.

When Neha answers, she edits the entry to `Status: ANSWERED` with her
decision underneath. A later package that sees an OPEN blocker from an
earlier one must read it before touching the same area.

## S10. At most three full-suite runs. Three must be green.

The full suite is 19 minutes. You get **three runs per package, maximum**.
Never more. S10 overrides S6 where they differ.

**Run 1 — the gate.** Green → push. Done.

If it fails, triage with S6 first. Those checks cost under a minute each:
is the failure in code this branch touched (`git diff --stat main..HEAD --
app alembic tests`), does the file pass alone, does it pass after its
predecessors. Fix whatever is genuinely yours.

**Before run 2, always recreate `ems_pro_test`.** This is not optional and
it is the single most useful thing you can do between runs.

CI starts from an **empty database on every run**. Your local test database
does not: tests marked `committed_rates` commit platform rate rows that are
never rolled back, so state piles up from one run to the next (S6's EPF
failure). A full run on a dirty database is not the run CI will do. A fresh
one is.

**Run 2 — fresh database, plus your fixes.** Green → push.

**Run 3 — the last one.** It must be green.

**If run 3 is not green: do not push.** Append to `BLOCKERS.md` (S9) with
every failing test by name, what you ruled out, and what you think is
wrong. Then stop that package and move to the next one that does not
depend on it.

### The rule that actually saves the time

**Every run must follow either a fix you made or a fresh database.** Never
spend 19 minutes to see whether a failure happens again. If you have
changed nothing and the database is already clean, a second run tells you
nothing you did not know.

Say in your reply how many full runs you used and what changed before each.
