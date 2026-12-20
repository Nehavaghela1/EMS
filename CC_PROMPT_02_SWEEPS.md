# Claude Code — Package 2: Three sweeps (headers, saved views, clickable counts)

Branch: `feat/ui-02-sweeps`
Cut from `main` **after package 1 has merged**. Do not stack.

Three jobs in one branch because all three touch the same files. Doing them
in three branches means opening the same 40 files three times.

---

## Job A — remove duplicate page headers

### The rule

If the navbar or the sub-navbar already names where the user is, the page
must not repeat that name as a heading.

Neha flagged this on roughly 25 screens while testing. It is the single
most repeated complaint in `UI_REBUILD_SPEC.md` (Rule A2).

### The work

`<PageHeader` appears **54 times** in `frontend/src`. Each one needs a
decision, not a blanket delete.

**Delete the header** when its `title` repeats the nav or sub-nav label the
user just clicked. Confirmed cases:

| File | Title that repeats the nav |
|---|---|
| `identity/pages/SettingsPage.tsx` | "Settings" |
| `settings/pages/EmployeeFieldsPage.tsx` | "Employee fields" |
| `settings/pages/PoliciesPage.tsx` | "Policies" |
| `settings/pages/LeaveTypesPage.tsx` | "Leave types" |
| `settings/pages/ImportExportPage.tsx` | "Import and export" |
| `settings/pages/PerformanceSettingsPage.tsx` | "Performance" |
| `settings/pages/ClearanceChecklistPage.tsx` | "Exit clearance checklist" |
| `settings/pages/PayrollTemplatesPage.tsx` | "Payslip and letter templates" |
| `identity/pages/SecurityPage.tsx` | "Sign-in security" |
| `hr/pages/OrgChartPage.tsx` | "Org chart" |
| `hr/pages/MyLettersPage.tsx` | "My letters" |
| `hr/pages/LetterRequestsPage.tsx` | "Letter requests" |
| `hr/pages/ClearanceQueuePage.tsx` | "Exit clearance queue" |
| `time_leave/pages/LeavePage.tsx` | "Leave" |
| `time_leave/pages/AttendancePage.tsx` | "Attendance" |
| `payroll/pages/PayrollInputsPage.tsx` | "Payroll inputs" |
| `payroll/pages/RaisesPage.tsx` | "Raises" |
| `platform/pages/AuditLogPage.tsx` | "Audit log" |
| `platform/pages/DashboardPage.tsx` | "Dashboard" |
| `platform/pages/ApprovalInboxPage.tsx` | "Approvals inbox" |
| `platform/pages/PlatformActivityPage.tsx` | "Company activity" |
| `platform/pages/PlatformHealthPage.tsx` | "Platform Health" |

Walk the other 32 yourself and apply the same test.

**Keep the header** when it carries information the nav does not: a record
name ("Priya Sharma"), a period ("March 2026 pay run"), a count, or a
status. A header that only repeats a nav label goes.

If `PageHeader` also renders actions or breadcrumbs, keep the component and
drop only the title — do not delete action buttons along with it.

### Also remove these specific blurbs

Named by Neha:

- Payroll: *"Welcome Neha! Owner / Org Head at anaya."*
- Employee payroll: *"Welcome Diya Sharma! Senior Backend Dev at Infiria Systems."*
- Payroll: the *"Documents"* sub-heading
- Reimbursements: the *"Payroll Setup / Raises / Reimbursements"* header
- Performance: *"End-of-cycle appraisals, final ratings distribution, and compensation revisions / Performance Summaries"*
- Goals: *"My Performance Goals"*
- Home: *"Executive Account — Attendance Exempt / Check-in / check-out tracking is disabled for your account by policy."*
- Employee leave: *"Leave Time & Leave"*
- Reimbursements: *"Submit official business expense claims and track payroll payout approvals"* (it is a sub-navbar item, not a description)

---

## Job B — the saved-view component

### What to build

One reusable component. Zoho calls it "Create View" and uses the same one
everywhere. Build it once in `frontend/src/shared/components/`.

```
<SavedViews
  entity="employees"
  columns={availableColumns}
  onChange={(view) => ...}
/>
```

It provides:

1. **View name** — free text
2. **Set as default**
3. **Visibility** — three choices:
   - Only me
   - All employees
   - Specific users, departments, roles or locations (multi-select, each)
4. **Column picker** — every field the entity stores, checkable, reorderable
5. **Criteria builder** — field / operator / value, with AND, at least two rows
6. **Save** and **Cancel**

### Backend

New table `saved_views`, inheriting `TenantBase`, with an RLS policy in the
same migration:

| Column | Notes |
|---|---|
| `entity` | Text — "employees", "attendance", … |
| `name` | Text |
| `is_default` | Boolean |
| `visibility` | Enum: `private`, `everyone`, `specific` |
| `columns_json` | JSONB — ordered list of column keys |
| `criteria_json` | JSONB |
| `created_by` | FK to the user |

Plus `saved_view_shares` for the `specific` case: `view_id` and exactly one
of `user_id`, `department_id`, `role`, `location_id`.

A view is readable by its creator, by everyone when `visibility` is
`everyone`, and by a matching share row when `specific`. Enforce that in
the service, not in the query the frontend sends.

### Where to wire it

Replace the existing non-working "customize column" control on:

- Employees directory
- Departments
- Designations
- Leave list
- Attendance list
- Assets register

Each gets its own `entity` value. The component is written once.

---

## Job C — clickable user counts

### The rule

Anywhere a count of people is displayed, clicking it opens the filtered list
of those people, and clicking a row opens that person's profile. One user or
fifty — the behaviour is identical. No special case for one.

### Where

| Page | Count shown |
|---|---|
| `settings/pages/PeopleListPage.tsx` — designations | users per designation |
| grades | users per grade |
| employment types | users per employment type |
| employee fields | users per field, where shown |
| departments | headcount |

Neha tested the designation one: it shows "2 users" and the click does
nothing.

### Build it as one component

`<PeopleCountLink count={n} filter={{designation_id: id}} />` — renders the
count, opens a drawer or page listing those people, each row linking to
`/employees/:id`.

Reuse the existing employee-list endpoint with a filter. Do not add a new
endpoint per entity.

---

## Permission rendering

This branch merges after package 1. Everything new here obeys Rule A1:

- `SavedViews` Save and Delete are absent for a `view` grant
- A "specific users" share list only offers people the user may see
- `PeopleCountLink` renders as plain text, not a link, when the user lacks
  `hr.employees` at `view`

Use `useCan` and `<Can>`. Do not branch on `user.role`.

---

## Tests

1. Header sweep: a test that renders every page in the list above and
   asserts no `<h1>` whose text equals the page's nav label. Drive it from
   `ROUTE_ACCESS` plus the nav config so it keeps working as pages are added.
2. `SavedViews` — create a view, reload, the columns and criteria round-trip.
3. A `private` view is invisible to another user in the same company.
4. An `everyone` view is visible to another user in the same company.
5. A `specific` view shared to department A is visible to a member of A and
   invisible to a member of B.
6. A view from another company returns **404**.
7. RLS: direct query as another tenant returns zero rows from `saved_views`
   and `saved_view_shares`.
8. `PeopleCountLink` with count 1 renders a link, not plain text. (The
   one-user case is the one that regresses.)
9. Clicking the count navigates to the filtered list; clicking a row
   navigates to that employee.
10. With a `view` grant, `SavedViews` renders with no Save button in the
    DOM. `queryBy`, not `getBy`.

---

## Gates

`scripts/preflight.sh`, once, at the end. `TZ=UTC` only. `venv`, never
`.venv`. On failure, re-run only the affected files.

---

## Rules

1. Three commits on one branch — one per job. One pull request.
2. One migration, covering `saved_views` and `saved_view_shares`, with RLS.
3. No heredocs. No `python -c`.
4. No `git checkout`, `switch`, `restore`, `reset`, `stash`.
5. Do not push until the full suite has passed in front of you.
6. Never merge. Neha opens and merges.

---

## Reply with

1. How many `PageHeader` titles you deleted, how many you kept, and the rule
   you applied to the 32 I did not list.
2. The migration filename and `down_revision`.
3. Which pages now use `SavedViews`, and the `entity` value for each.
4. Any page where removing the header left the screen looking unfinished —
   say so rather than putting it back.
5. Any skipped test, by name.
6. The final line of preflight.

Stop and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/ui-02-sweeps`**

The package before this one is on branch **`feat/ui-01-permission-rendering`**.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `feat/ui-01-permission-rendering` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep ui-01-permission-rendering`
2. **If it is merged** — cut `feat/ui-02-sweeps` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/ui-02-sweeps` from `feat/ui-01-permission-rendering`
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
   `git push -u origin feat/ui-02-sweeps`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**Package 3 (CC_PROMPT_03_NAV_DASHBOARDS.md)**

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
