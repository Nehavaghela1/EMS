# Claude Code — Package 5: Pay run wizard and payroll screen fixes

Branch: `feat/payroll-05-run-wizard`
Cut from `main` after package 3 has merged.

---

## 1. The six-step pay run

### Reconstruction notice — read this first

Neha specified a six-step pay run. That specification is not written down
anywhere in this repo. The six steps below were reconstructed from the
backend's own state machine, which already exists:

```python
class PayrollRunStatus(str, enum.Enum):
    draft = "draft"
    processing = "processing"
    pending_approval = "pending_approval"
    approved = "approved"
    paid = "paid"
    failed = "failed"
```

**Before building the wizard, confirm these six steps with Neha.** If they
differ, the step list changes and everything else in this section still
holds.

| Step | What happens | Run status |
|---|---|---|
| 1 | Select period and run type (regular / off-cycle) | — |
| 2 | **Validate** — every blocking error listed, run cannot advance until clear | `draft` |
| 3 | Compute | `processing` |
| 4 | Review totals — employees, gross, deductions, net, employer cost | `pending_approval` |
| 5 | Approve | `approved` |
| 6 | Release payslips / mark paid | `paid` |

`PayrollRun` already carries `total_employees`, `total_gross`,
`total_deductions`, `total_net`, `total_employer_cost`, `error_message`,
`skipped_json`, `approved_by`, `approved_at`, `pay_date`. Step 4 reads
those columns. Do not recompute them in the frontend (Rule 13 — never
display a money figure the backend did not compute).

---

## 2. Step 2 — the blocking error log

This is the part that matters and the part that is missing.

### Rules

1. **The run cannot advance while any error is open.** The button to
   continue is absent, not disabled.
2. **Every error is listed at once.** Not the first one. A payroll manager
   needs to see all twelve problems before they start fixing, not discover
   them one at a time across twelve runs.
3. **Each entry says what the error is and what it blocks.** The standard:

   > Employee E-0142 (Priya Sharma) has no salary structure assigned, so
   > gross cannot be computed.

   Not acceptable:

   > Validation failed.

4. An error the business allows to be overridden is **marked as
   overridable**. Overriding records who did it and why, and the entry
   **stays in the log marked as overridden** rather than disappearing.
5. Each entry links to the record that caused it, so the fix is one click
   away.

### Backend

New table `payroll_run_validations`, `TenantBase`, RLS in the same
migration:

| Column | Notes |
|---|---|
| `run_id` | FK to `payroll_runs`, cascade |
| `severity` | Enum: `error`, `warning` |
| `code` | Text — a stable machine code |
| `message` | Text — the human sentence |
| `employee_id` | FK, nullable |
| `entity_type` / `entity_id` | What to link to |
| `is_overridable` | Boolean |
| `overridden_by` / `overridden_at` / `override_reason` | Nullable |

Validation runs as a service method that returns every finding, writes them
all, and returns a count. The run advances only when no `error` row remains
un-overridden.

### Checks to implement

At minimum. Add any the existing code already knows how to detect:

- Employee with no salary structure assigned
- Salary structure with components that do not total the gross
- Employee with no bank details, where payment needs them
- Attendance not locked for the period
- A leave request still pending that affects loss of pay
- Statutory settings missing for the employee's country or state
- A component with no value where the structure says it is mandatory
- An employee joined or left mid-period with no pro-rata rule resolved
- A previous run for the same period that is not closed
- Negative net pay

Each produces a row with a sentence naming the employee and the reason.

---

## 3. Payroll screen fixes

All reported by Neha while testing.

| # | Fix |
|---|---|
| 1 | `/payroll` opens `/payroll/payslip` directly. It must open the payroll structure page first. |
| 2 | The F&F statement does not open. Fix it. |
| 3 | Two links collide on the F&F row — one blue, one green. One link, one action. |
| 4 | F&F appears for everyone. It must appear **only for people in a notice period**. |
| 5 | F&F is a bare link with nothing around it. Build it a real screen. |
| 6 | **Print** opens a window that is not a page layout. It must render the payslip as a printable page. |
| 7 | Closing print leaves a full payslip tab behind. It must close cleanly. |
| 8 | **Download** opens the print dialog. Download must download the file directly, with no dialog. |
| 9 | Screens are too narrow. Widen them to fit. |
| 10 | Employee payroll shows a red popup on click. Find it and fix it. |
| 11 | Payroll settings: the filter is above but results render below rather than on one screen. Put them on one screen. |

Items 6, 7 and 8 are the same bug family: print and download were wired to
the same handler. Separate them.

### Payslip template

`app/modules/payroll/service.py:4317` calls
`DocumentTemplateService(self.db).resolve(company_id, "payslip")`, and
`resolve` at line 6944 returns the saved layout plus merged options. So a
saved default template **is** what the payslip job uses. Print and download
must render from that same template — not from a second hard-coded layout.

---

## 4. Payroll configuration to add

Named in `UI_REBUILD_SPEC.md` section G2:

- Whether the tax breakdown appears on the payslip
- Which components appear on the payslip and which stay internal
- Rounding rule per component
- Arrears handling
- Who may override a computed figure, and whether a reason is mandatory
- Payslip release date relative to the pay date

Each is a setting in the closed catalogue
(`app/core/settings_catalogue.py`), not a free-form key.

---

## 5. Non-negotiables

1. Money is `Decimal` with explicit `ROUND_HALF_UP`. Never float.
2. Rule 13: never display a money figure the backend did not compute.
3. Rule 14: a control either does the thing or it is not there.
4. `company_id` from the verified JWT only.
5. Services raise `AppError`. Repositories never commit.
6. Another tenant's run returns **404**, not 403.
7. Nothing hardcoded to one country. Where a country's rules differ by
   state, the state decides.
8. Permission rendering per package 1 — `useCan`, `<Can>`, no `user.role`
   branching.
9. No duplicate page header (package 2, Rule A2).

---

## 6. Tests

1. A run with one validation error cannot advance — the continue control is
   absent from the DOM.
2. A run with twelve errors lists **all twelve**, not one.
3. An error message for a missing salary structure contains the employee
   code and the word "structure".
4. Overriding an overridable error records who and why, and the row is
   still returned, marked overridden.
5. A non-overridable error cannot be overridden — the API refuses.
6. Once every error is cleared or overridden, the run advances to
   `processing`.
7. Step 4 totals come from the run row. Assert the frontend does no
   arithmetic — a test that the rendered total equals the API value exactly,
   including when the API value is a string decimal.
8. F&F is visible for an employee in a notice period and **absent** for one
   who is not.
9. Download returns a file response; it does not open print. Assert the
   content-disposition header.
10. Print renders from the saved payslip template — change the template,
    assert the printed output changes.
11. A run from another company returns **404**.
12. RLS on `payroll_run_validations`.
13. A view-only user sees no Approve and no Run control in the DOM.
14. A `Decimal` round-trip test: a net of 1234.565 rounds half-up to
    1234.57, not 1234.56.

---

## 7. Gates

`scripts/preflight.sh`, once, at the end. `TZ=UTC` only. `venv`, never
`.venv`. On failure re-run only affected files.

---

## 8. Rules

1. Three commits: validation backend, wizard frontend, screen fixes. One
   pull request.
2. One migration for `payroll_run_validations`, with RLS.
3. No heredocs. No `python -c`.
4. No `git checkout`, `switch`, `restore`, `reset`, `stash`.
5. Do not push until the full suite has passed in front of you.
6. Never merge.

---

## 9. Reply with

1. **Whether Neha confirmed the six steps** before you built them. If the
   confirmation did not arrive, say what you built and that it is the
   reconstruction.
2. The full list of validation checks you implemented, and any you could
   not because the data is not there.
3. Which checks you marked overridable, and why.
4. How print and download were wired before, and how they are wired now.
5. Any skipped test, by name.
6. The final line of preflight.

Stop and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/payroll-05-run-wizard`**

The package before this one is on branch **`feat/ui-03-nav-dashboards`**.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `feat/ui-03-nav-dashboards` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep ui-03-nav-dashboards`
2. **If it is merged** — cut `feat/payroll-05-run-wizard` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/payroll-05-run-wizard` from `feat/ui-03-nav-dashboards`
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
   `git push -u origin feat/payroll-05-run-wizard`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**Package 6 (CC_PROMPT_06_ASSETS.md)**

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
