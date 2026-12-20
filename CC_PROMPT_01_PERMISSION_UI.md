# Claude Code — Package 1: Permission-driven UI

Branch: `feat/ui-01-permission-rendering`
Cut it from current `main`. Do not stack it on any other branch.

Read this whole file before writing any code.

---

## 1. The bug, stated exactly

A user opens a page they may only **view**. The Edit button is drawn. They
click it, change something, press Save. The backend refuses with 403 and
the screen shows "you do not have access".

That is a frontend defect. The backend did its job. The frontend asked a
question it had no business asking.

**The rule: a control that the backend will refuse must never be drawn.**

---

## 2. What already exists — do not rebuild it

Two pieces are already correct. Use them. Do not invent a parallel system.

**`frontend/src/app/useCan.ts`** — the hook. It reads the signed-in user's
grants and answers yes or no:

```ts
useCan(key: string, level: "none"|"view"|"operate"|"configure", scope?: ...)
```

Levels are ranked `none < view < operate < configure`. Scopes are ranked
`own < team < department < location < company`. An owner always passes. A
`super_admin` never passes a company key.

**`frontend/src/app/routeAccess.ts`** — the `ROUTE_ACCESS` table, 133 lines,
used by the route guard, the sidebar, the search shortcuts and the Settings
menu. Route-level gating already works.

The keys themselves live in `app/core/permission_catalogue.py`. Use the keys
that are already there. Do not add a key in this package.

---

## 3. Where the gap actually is — measured

I counted on `main` at commit `b3bb92a`:

- 71 page components exist.
- **28 call `useCan`.**
- **43 do not.**

Those 43 draw their Add, Edit, Delete and Save controls unconditionally.
That is the entire bug. It is not a design problem and it is not a backend
problem — it is 43 files that never ask.

### 3.1 The work list

These pages must gate their controls. The number is how many `onClick` /
`<button>` / `type="submit"` occurrences each file has today, so you can see
the size before you open it.

**Settings (highest value — this is where Neha tested)**

| Controls | File |
|---|---|
| 26 | `modules/settings/pages/PayrollTemplatesPage.tsx` |
| 18 | `modules/settings/pages/CompanyLocalePage.tsx` |
| 14 | `modules/settings/pages/ApprovalsPage.tsx` |
| 12 | `modules/settings/pages/TemplatesPage.tsx` |
| 8 | `modules/settings/pages/RolesPermissionsPage.tsx` |
| 8 | `modules/settings/pages/LocationFormPage.tsx` |
| 6 | `modules/settings/pages/ImportExportPage.tsx` |
| 4 | `modules/settings/pages/OvertimePage.tsx` |
| 4 | `modules/settings/pages/ClearanceChecklistPage.tsx` |
| 3 | `modules/settings/pages/LocationListPage.tsx` |
| 3 | `modules/settings/pages/CompanyLifecyclePage.tsx` |
| 2 | `modules/settings/pages/PoliciesPage.tsx` |
| 2 | `modules/settings/pages/NotificationsPage.tsx` |
| 1 | `modules/settings/pages/ProfileSelfEditPage.tsx` |
| 1 | `modules/settings/pages/CompanyPrivacyPage.tsx` |
| 1 | `modules/settings/pages/CompanyBrandingPage.tsx` |

**Payroll**

| Controls | File |
|---|---|
| 37 | `modules/payroll/pages/MyPayslipPage.tsx` |
| 34 | `modules/payroll/pages/PayrollSetupPage.tsx` |
| 18 | `modules/payroll/pages/PayrollDocumentsPage.tsx` |
| 13 | `modules/payroll/pages/PayrollInputsPage.tsx` |

**HR**

| Controls | File |
|---|---|
| 11 | `modules/hr/pages/LetterRequestsPage.tsx` |
| 6 | `modules/hr/pages/MyLettersPage.tsx` |
| 4 | `modules/hr/pages/MyProfileChangesPage.tsx` |
| 2 | `modules/hr/pages/OrgChartPage.tsx` |
| — | `modules/hr/pages/ClearanceQueuePage.tsx` |

**Performance**

| Controls | File |
|---|---|
| 35 | `modules/performance/pages/TeamGoalsPage.tsx` |
| 5 | `modules/performance/pages/PerformanceSummariesPage.tsx` |
| 5 | `modules/performance/pages/EvalMethodsPage.tsx` |

**Time & leave**

| Controls | File |
|---|---|
| 17 | `modules/time_leave/pages/ShiftRosterPage.tsx` |

**Chat**

| Controls | File |
|---|---|
| 7 | `modules/chat/pages/ChatPage.tsx` |

### 3.2 Explicitly out of scope

Do not touch these. They are correct as they are, and changing them will
break sign-in.

- `modules/identity/pages/LoginPage.tsx`
- `modules/identity/pages/RegisterCompanyPage.tsx`
- `modules/identity/pages/ActivatePage.tsx`
- `modules/identity/pages/ForgotPasswordPage.tsx`
- `modules/identity/pages/CreateWorkspacePage.tsx`

These run before a user has grants. There is nothing to check.

Also out of scope — gated by role, not by the company matrix:

- everything under `modules/platform/pages/` except `ApprovalInboxPage.tsx`
- `shared/components/NotFoundPage.tsx`

`modules/identity/pages/SecurityPage.tsx` and
`modules/identity/pages/AdminDashboardPage.tsx`: leave for now, note them in
your reply.

---

## 4. The rule to implement

For every page in the work list, for every control on it:

| Grant | Behaviour |
|---|---|
| `none` | The page is not routable and the nav link is absent. If the thing is a **card or section inside** a page the user may open, that card is **not rendered**. Not a message, not an empty state, not a disabled box — the element is absent from the DOM. |
| `view` | The page or card renders, read-only. Every Add, Create, Edit, Delete, Save, Import, Approve and Reject control is **absent from the DOM**. Not `disabled`. Not greyed. Absent. |
| `operate` | Add / Create / Submit appear. Edit appears only where the catalogue key for editing also passes. Delete and Configure do not. |
| `configure` | Everything. |

Four things that follow from this and are easy to get wrong:

1. **`disabled` is not good enough.** Neha's complaint is partly that a
   control appears and then fails. A disabled control still appears. Remove
   the element.
2. **An empty page is a bug.** If a user may not view a page at all, there
   must be no route and no link. They must never arrive at a page that says
   they cannot be there.
3. **Form fields follow the same rule.** On a `view` grant, render the value
   as text, not as an input the user can type into and then fail to save.
4. **HR is not special.** HR has whatever the owner granted. Read the same
   grants through the same hook. Never branch on `user.role === "hr_admin"`
   to decide whether a button appears.

---

## 5. Build it in this order

### Commit 1 — the primitives

Add to `frontend/src/app/`:

**`Can.tsx`** — a render-guard component, so a page reads clearly:

```tsx
<Can k="company.locations" level="operate">
  <button onClick={addLocation}>Add location</button>
</Can>
```

It renders `children` when `useCan(k, level, scope)` passes, and `null`
otherwise. It takes an optional `fallback` for the rare case where a
read-only replacement is wanted (a value rendered as text instead of an
input). No `disabled` prop. Do not add one.

**`useCanEdit.ts`** — a small helper returning
`{ canView, canOperate, canConfigure }` for one key in one call, so a page
with twenty controls makes one hook call rather than twenty.

Unit-test both in `frontend/src/app/__tests__/`. The existing
`useCan.test.tsx` shows the pattern for faking a user.

### Commit 2 — settings and payroll

Apply the rule to the Settings and Payroll files in the work list. These are
the ones Neha tested, so they come first.

### Commit 3 — hr, performance, time_leave, chat

The rest of the work list.

Two or three commits on one branch. One pull request.

---

## 6. Route table gaps

While you are in `routeAccess.ts`:

Every route registered in the router must have an entry in `ROUTE_ACCESS`.
Write a test that walks the router's route definitions and asserts each path
is present in the table. If any are missing, add them using the key of the
API route that page loads — the same convention the file's own header
describes. Do not invent keys.

---

## 7. Tests

Put them in `frontend/src/**/__tests__/`. Vitest, as the repo already does.

### 7.1 The pattern that proves it

For each of these pages, two tests with **no code change between them** —
only the user's grants differ. This is the pattern Neha asked for in
package 54 and it is the one that actually proves the rule:

- `PayrollTemplatesPage`
- `CompanyLocalePage`
- `ApprovalsPage`
- `LocationListPage`
- `TeamGoalsPage`
- `ShiftRosterPage`
- `ClearanceChecklistPage`

**Test A** — user granted `view` on the page's key. Assert that the page
renders, and that `queryByRole("button", { name: /add|create|edit|delete|save/i })`
returns **null**. Use `queryBy`, not `getBy` — the element must be absent,
and `getBy` throws rather than returning null.

**Test B** — same page, same render, user granted `configure`. Assert the
same controls are present.

Say in your reply, for each of the seven, that nothing but the grant changed
between A and B.

### 7.2 Three more

8. **No disabled survivors.** A test that renders every page in the work
   list with a `view` grant and asserts no element matching
   `button[disabled]` carrying an action word in its label. This catches the
   lazy fix.

9. **Route table completeness.** The test from section 6.

10. **No role branching.** A test — or a lint rule if you prefer — asserting
    that no file under `frontend/src/modules/` compares `user.role` to
    `"hr_admin"` or `"manager"` to decide whether to render a control.
    Existing legitimate uses may be allow-listed by path, but list them in
    your reply and say why each is legitimate.

---

## 8. Gates

Run these once, at the end, in this order. Do not run the full suite more
than once.

```
venv/bin/ruff check .
venv/bin/ruff format --check .
venv/bin/mypy app
venv/bin/alembic check
venv/bin/alembic heads
cd frontend && npm run lint && npx tsc -b && npm run test -- --run && npm run build
cd .. && TZ=UTC venv/bin/pytest -q -rs
```

`venv`, never `.venv`. `scripts/preflight.sh` is now a strict superset of CI
(commit `d5bb8bd`) — run it rather than assembling the list by hand, and use
`--fast` only while iterating, never as the final gate.

If a step fails, re-run **only the affected files**, not the whole suite.

---

## 9. Rules for this branch

1. No backend behaviour change. This package is frontend plus the route
   table. If you find a backend guard that is wrong, write it in your reply;
   do not fix it here.
2. No new permission keys. Use `app/core/permission_catalogue.py` as it
   stands.
3. No migration.
4. No heredocs. No `python -c`.
5. Do not run `git checkout`, `switch`, `restore`, `reset` or `stash`.
6. Do not push until the full suite has passed in front of you. Do not push
   after fixing one failure and assuming the rest hold.
7. Never merge. Neha opens and merges the pull request.
8. A control either does the thing or it is not there. (Rule 14.)

---

## 10. What to put in your reply

1. The list of files you changed, with the key each page now gates on.
2. For each of the seven paired tests, confirmation that only the grant
   differed between A and B.
3. Any route you added to `ROUTE_ACCESS`, and which API route's key you took
   it from.
4. Any `user.role` comparison you allow-listed, and why.
5. `SecurityPage.tsx` and `AdminDashboardPage.tsx` — what you found, and
   what you recommend.
6. Any page where the correct key was genuinely unclear. Name it and say
   what you chose. Do not guess silently.
7. The final line of the full suite run.

Stop after that and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/ui-01-permission-rendering`**

Cut it from current `origin/main`. Nothing precedes it, so there is
nothing to check.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `(not applicable)` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep main`
2. **If it is merged** — cut `feat/ui-01-permission-rendering` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/ui-01-permission-rendering` from `origin/main`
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
   `git push -u origin feat/ui-01-permission-rendering`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**Package 2 (CC_PROMPT_02_SWEEPS.md)**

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
