# PACKAGE 8 — THE SIX-STEP PAY RUN

Read this whole file before you touch anything.

You are building the pay run for EMS Pro: a six-step wizard that gates
finalization, plus the three shared components the rest of payroll will
reuse. The spec is `PAYRUN_SPEC.md` (items P1–P54) and
`PAYROLL_SPEC.md` (items L1–L56) in the repo root. `DECISIONS.md`
answers every question that was open. **All three are already written
and settled. Do not redesign anything in them.**

**Branch: `feat/payrun-08-six-steps`**

---

## WHAT ALREADY EXISTS — READ THIS FIRST

The backend is further along than it looks. **Extend it; do not
rebuild it.** Verify each of these before writing a line:

| Already built | Where |
|---|---|
| `PayrollRun`, `PayrollRunStatus`, `PayrollRunType` | `app/modules/payroll/models.py:512` |
| `PayrollRunValidation` — the run gate's finding log | `models.py:1097` |
| `PayrollRunPayment` — per-employee lines, encrypted account | `models.py:688` |
| Readiness checks | `GET /payroll/runs/readiness` → `PayrollReadiness{ready, checks[]}` |
| Validation log and refresh | `GET /payroll/runs/validations`, `POST /payroll/runs/validations/refresh` |
| Create / list / get a run | `POST,GET /payroll/runs`, `GET /payroll/runs/{id}` |
| Approve, payment file, payments | `/payroll/runs/{id}/approve`, `/payment-file`, `/payments` |
| Attendance lock / unlock for a run | `/payroll/runs/{id}/lock-attendance` |
| Ad-hoc payments and deductions | `/payroll/adjustments`, `/adjustments/work-out` |
| Salary holds | `/payroll/holds`, `/holds/{id}/release` |
| Statutory overrides | `GET/PUT/DELETE /payroll/overrides` |
| Overtime policies | `/payroll/overtime` |
| Salary revisions | `/payroll/raises` |
| Frontend | `PayrollRunPage.tsx` (1,982 lines), `PayrollInputsPage.tsx`, `ValidationLog.tsx`, `FnFPage.tsx` |

`PayrollRunPage.tsx` today is **one long page**. This package turns it
into the six-step wizard. Most of its logic is reusable — read it
before you delete anything.

Shared components from earlier packages you **must reuse, not
rebuild**: `Can.tsx`, `useCan.ts`, `useCanEdit.ts`, `PageHeader.tsx`,
`SavedViews.tsx`, `savedViewRules.ts`, `PeopleCountLink.tsx`,
`Drawer.tsx`. Check `PACKAGE_LOG.md` for anything added since.

---

## THE THREE SHARED COMPONENTS — BUILD THESE FIRST

Everything else depends on them. Build and test them before the steps.

### 8.1 `OverrideField` — the override contract (L5–L10)

One component, used in step 1's LOP adjustment, step 6's statutory
overrides, and later by performance normalization. Props and behaviour:

| Element | Rule |
|---|---|
| System value | rendered read-only, labelled as system-computed |
| Override input | empty means "no override" |
| Final value | **from the backend**, read-only, never computed in the browser |
| Comment | **mandatory** — the save call must be refused server-side without it, not just disabled in the UI |
| Who and when | shown on the row, captured automatically |
| Scope | the component renders the words "this period only" or "standing" from a prop |
| Delete | restores the system value, and is itself audited |

Server-side rules, enforced in the service layer:

- an override never writes to the underlying configuration (L7)
- every create, change and delete writes an audit entry carrying the
  before value, the after value, the comment, the actor and the period
- an override on a finalized period is refused

Write it at `frontend/src/shared/components/OverrideField.tsx` with
tests. Name it in `PACKAGE_LOG.md`.

### 8.2 `ImportWizard` — one import, reused everywhere (P9)

Three sub-steps: **Upload Template → Match Columns → Preview Data**.

- a **Download Excel Template** link, and the template downloads
  **already filled with the current rows** so the user edits rather
  than types (L13)
- numbered instructions on the left, required columns on the right
- re-importing the same sheet with changed values **overwrites** the
  previous import
- Preview Data shows what will change before anything is written, with
  per-row errors named

Used in this package by LOP summary, LOP reversal, bonuses, ad-hoc
payments, ad-hoc deductions and overrides. Build it once, generically:
it takes a column definition, a validation endpoint and a commit
endpoint.

`frontend/src/shared/components/ImportWizard.tsx`, with tests.

### 8.3 `StepGate` — the six-card gate (P1–P4)

The card grid, the progress bar, the ticks, the "Last changed by"
lines, and the rule that the primary action stays disabled until every
step is complete, **with the reason on hover**.

Make it generic over a step list. **The performance cycle wizard will
reuse this** (section 21 of `PERFORMANCE_SPEC.md`), so do not bake
payroll words into it.

`frontend/src/shared/components/StepGate.tsx`, with tests.

---

## BACKEND WORK

### 8.4 New models and the migration

One migration, every table with `TenantBase` and an RLS policy in the
**same migration**, as every other tenant table in this repo.

**`payroll_lop_summaries`** — one row per employee per period.
`period_year`, `period_month`, `employee_id`, `actual_lop_days`
(computed from attendance and leave), `lop_adjustment_days` (nullable,
may be negative), `final_lop_days` (computed, stored), `comment`,
plus the usual audit columns.

`final_lop_days` is computed **in the service**, never in the browser
(P6). Reject a save that would make it negative.

**`payroll_lop_reversals`** — `period_year`, `period_month` (the
period being paid), `source_period_year`, `source_period_month` (the
earlier period being corrected), `employee_id`, `reversed_days`,
`comment`. The reversal pays forward into the current period and
surfaces under Arrears (P38). Refuse a reversal against a period that
was never finalized.

**`payroll_bonuses`** — `employee_id`, `payout_date`, `bonus_type`,
`amount`, `pay_action`, `comment`, `paid_amount`,
`carried_forward_amount`, `status`.

`pay_action` is an enum: `pay`, `hold`, `void`, `paid_outside`,
`partially_paid`. For `partially_paid` the service takes **either** an
amount **or** a percentage and a remainder decision of `carry_forward`
or `void`, and computes `paid_amount` and `carried_forward_amount`
itself. A carried-forward remainder becomes a **pending bonus for a
later period** and must appear by itself in the next run (L51).

**`payroll_deduction_recoveries`** — the recovery schedule (L53, P35).
`employee_id`, `origin_type`, `origin_id`, `total_amount`,
`recovered_to_date`, `outstanding`, `instalment_amount`,
`instalment_count`, `remainder_action`, `comment`.

Two rules the service enforces:

- **the net-pay floor (L54).** Net pay may not fall below the
  company's configured minimum. If an instalment would breach it,
  reduce this period's instalment, carry the rest forward
  automatically, and record that it happened so the row can say so.
- **the origin travels with it (L55).** `origin_type` and `origin_id`
  are surfaced to the employee on the payslip and to HR on the row.

**`payroll_run_unlocks`** — `run_id`, `unlocked_by`, `reason`
(**not nullable**), `approved_by`, `approved_at`, `unlocked_at`.

### 8.5 Unlock policy — two settings (D1)

Add to company payroll settings:

- `unlock_window`: `never` | `until_paid` | `always`. Default
  `until_paid`.
- `unlock_requires_approval`: boolean, default false. Irrelevant and
  hidden when `unlock_window` is `never`.

`POST /payroll/runs/{id}/unlock` enforces, in this order:

1. caller has `payroll.runs` at `configure` — else 403
2. `unlock_window` is not `never` — else 409 naming the policy
3. if `until_paid`: no payment batch marked paid, no payslip released,
   no statutory filing generated — else 409 naming which one blocked it
4. a reason is present and non-empty — else 422
5. if `unlock_requires_approval`: create a pending request rather than
   unlocking, and return 202

Every outcome writes an audit entry. The reason is shown on the period
afterwards, permanently.

### 8.6 Net Salary Review and the compare drawer (P42, P43)

`GET /payroll/runs/{id}/net-salary-review` returns, per employee:
previous-period gross, payable days and LOP days; this period's same
three; **percent change**; and a **reason** list naming what moved —
`["Loss of pay days", "Yearly Bonus", "Webinar Allowance"]` — or
`["Processed for first time"]`.

`GET /payroll/runs/{id}/compare/{employee_id}` returns one row per pay
item: name, previous amount, current amount, change, change percent.
**Every** earning, deduction and contribution, including items that are
new this period with a previous value of zero.

Both computed server-side. Money is `Decimal` with explicit
`ROUND_HALF_UP`, never float.

### 8.7 Step completion

`POST /payroll/runs/{id}/steps/{step_key}/complete` marks a step done
and records actor and timestamp. `GET /payroll/runs/{id}/steps`
returns all six with their state and "last changed" information.

Reuse the existing `readiness` endpoint for whether Finalize may be
enabled — **do not write a second readiness implementation.**

### 8.8 Step 6 is country-driven (P11, D4)

Do **not** hardcode PT, ESI, TDS, LWF. Step 6 renders **one sub-step
per statutory component configured for the company's country**, read
from the existing statutory configuration. India's default set is PT,
EPF, ESI, TDS, LWF. A country with no components gets a step with
nothing to do, which **auto-completes**.

The step's title is generated from the component list. The same rule
governs the KPI breakdown tooltips (P16).

---

## FRONTEND WORK

### 8.9 The shell (P13–P20)

Rebuild `PayrollRunPage.tsx` around `StepGate`:

- **pay group selector** at the top with the company name beneath
- **month strip**, horizontally scrollable, five states —
  `NO DATA` · `COMPLETED` · `PENDING` · `CURRENT` · `UPCOMING` — with
  a caret under the selected period
- **summary band**: Total Employees with joiner/leaver arrows,
  Calendar Days, Payroll Processed `x / y`, and the equation
  **Total Payroll Cost = Employee Deposit + Total Deductions + Total
  Contributions** rendered with real `=` and `+` signs, each figure
  showing last period's value beneath in green or red
- **breakdown tooltips** on Total Deductions and Total Contributions,
  lines driven by configuration (8.8)
- **six cards**, two columns, three rows, in the P17 order
- **three buttons**: Preview Run Payroll · Review all employees ·
  Finalize Payroll, with the "Last Preview Run on …" line above
- **activity rail** on the right, newest first, reading the audit log,
  aborted finalizations in red
- after finalization the section **collapses** to a row with a
  `FINALIZED` badge, who and when, and an overflow menu holding Unlock

### 8.10 The six steps

Each opens a modal titled `<Step name>: <MON-YYYY>` with numbered
sub-steps across the top, **Save & Continue**, and **Back**. Saving the
last sub-step completes the step and closes the modal.

Build every sub-step exactly as `PAYRUN_SPEC.md` P21–P39 describes.
Do not abbreviate and do not merge sub-steps.

| Step | Sub-steps |
|---|---|
| 1 Leaves, Attendance & Daily Wages | Leave Applied · No Attendance · LOP Summary · LOP Reversal |
| 2 New Joinees & Exits | New Joinees · Employee in Exit Process · Full & Final Settlement |
| 3 Bonus, Salary Revisions & Overtime | Bonus · Salary Revision · Overtime Payment · Shift Allowance |
| 4 Reimbursement, Adhoc Payment, Deduction | Salary Component Claim · Expenses · Adhoc Payments · Adhoc Deductions |
| 5 Salaries on Hold & Arrears | Salary Processing on Hold · Salary Payout on Hold · Arrears |
| 6 Override | one per configured statutory component (8.8) |

**The propagation rule (L48–L50) is the point of this whole package.**
Every sub-step reads **live** from records that already exist
elsewhere. A bonus added on an employee's pay page with a payout date
in this period must appear in step 3 **by itself**, with no second
entry anywhere. Approving a leave in step 1 **is** the leave module's
approval — same record, same audit entry, same notification, not a
copy. If you find yourself writing a second table to hold something the
system already has, stop and re-read L48.

### 8.11 Preview, Review, Finalize (P40–P48)

- **Preview Run Payroll** recomputes everything and refreshes the
  summary band. Nothing saved in a step reaches the figures until this
  runs (P5), and the page must say so in plain words.
- **Review all employees** — a modal with Net Salary Review and
  Unprocessed Salaries, Continue / Back / Close.
- **Net Salary Review** per P42, with **View Detail** opening the
  compare drawer (P43).
- **Unprocessed Salaries** per P44. The **Logs** column shows a count
  that opens a popover of **clickable fix links** that navigate to the
  screen that fixes the problem and **return the user to where they
  were, with their filter intact** (L14). Not descriptions — routes.
- **Finalize blocked** opens `Confirm Payroll Finalization` with a red
  bar and the abort message pointing at Review All Employees →
  Unprocessed Salaries. One Close button. Nothing is written.
- **Finalize successful** shows the green bar and Done. Finalization is
  **atomic** — every employee's pay for the period in one transaction,
  or none.

### 8.12 Ergonomics — not optional (L11–L20)

These are acceptance criteria, not polish:

- **bulk everywhere**: checkboxes, select-all that respects the current
  filter, actions in a bar above the grid
- **inline grid editing** for single-value cells: Enter commits and
  moves down, Tab moves right, Escape cancels
- **import and export on every list**, via `ImportWizard`
- **autosave drafts**; closing a modal with unsaved changes asks first
- **counts** on every entry point, zero shown as zero
- **filters persist** per user per screen via `SavedViews`
- **progress bars with real progress** on preview, finalize and import,
  and a result summary naming what succeeded and what did not

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` comes from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a password, token, bank account or tax identifier
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a money figure, a day count or a percent
  the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`:
  `payroll.runs` at `view` sees the run read-only with every action
  control **absent**, not disabled; `operate` runs and finalizes;
  `configure` also changes pay groups, statutory setup and the unlock
  policy
- no heredocs, no `python -c`

---

## WHAT DONE LOOKS LIKE

1. The six cards gate Finalize. It is disabled until 6 of 6, and
   hovering says why.
2. A bonus added on an employee's pay page appears in step 3 without
   anyone entering it twice.
3. A 50,000 deduction can be recovered over instalments, never takes
   net pay below the floor, and shows its outstanding balance each
   period until it reaches zero.
4. Finalize with a missing bank account aborts, and the fix link in
   Unprocessed Salaries goes to the right screen and comes back.
5. Preview → Review → Finalize succeeds and the section collapses to
   the FINALIZED badge.
6. `OverrideField`, `ImportWizard` and `StepGate` exist as shared
   components with tests, and are named in `PACKAGE_LOG.md`.
7. Step 6 renders from configuration. Changing the company's country
   changes the sub-steps with no code change.
8. Isolation tests: another tenant's run, LOP row, bonus, recovery and
   unlock each return 404.

---

## S1. Which branch to cut from

This package's branch: **`feat/payrun-08-six-steps`**

The package before this one is **package 7, `feat/chat-07-rebuild`**.

1. `git fetch origin`, then
   `git branch -r --merged origin/main | grep chat-07-rebuild`
2. **If merged** — cut `feat/payrun-08-six-steps` from `origin/main`.
   Expected: package 7 merged in PR #182.
3. **If not merged** — cut from `feat/chat-07-rebuild` and say so.
4. Never cut from a branch behind the one before it, and never rebase a
   branch something is stacked on. If a rebase looks necessary, **stop
   and say so** instead of doing it.

Create the branch without `git checkout`, `switch`, `restore`, `reset`
or `stash`.

## S2. Finish the job — do not stop at the first obstacle

Carry this package through to a **green full suite**, then push.

**Local database problems are yours to fix.** You are authorised to
drop and recreate the **test** database `ems_pro_test`, run
`alembic upgrade head` on dev, and re-stamp a database whose revision
disagrees with its tables. Do it; do not ask.

**You are never authorised to:** touch `.env`, print or log a secret,
run `git checkout` / `switch` / `restore` / `reset` / `stash`,
force-push, or merge.

## S3. Push when green

1. `scripts/preflight.sh` once (it includes `TZ=UTC venv/bin/pytest -q -rs`)
2. Only when green: `git push -u origin feat/payrun-08-six-steps`
3. Report the final line of the suite and the branch name
4. **Never merge.** Neha opens and merges the pull request.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is
**package 9 — payroll outcome, payment batches, payslips and the
payroll dashboard**. Neha starts it in a **new conversation**. You do
not start it yourself.

## S5. Commit count

Three or four commits is the guide, not a rule — the shared components,
the backend, the steps, the shell are natural parts. One pull request
either way.

## S6. One full run. Do not re-run the suite to chase a failure.

The backend suite is around 3,460 tests and takes about 19 minutes. Run
it **once**. If it fails, triage before anything else:

```
git diff --stat main..HEAD -- app alembic tests
```

If that is empty, the failure is not yours. Then, in order, each under
a minute: run the failing file alone; run it after its predecessors;
recreate `ems_pro_test` and run it again. If all three pass, **name the
failure in your reply, say what you ruled out, and push.**

### Known pre-existing flake — do not chase it

`tests/integration/test_config_effects_attendance.py::test_locale_date_format`
failing with *"No EPF rate is in force on 2026-11-01"*.

`tests/rules/test_5_4_payroll_runs.py` is marked `committed_rates` and
commits platform rate rows that are never rolled back, so state
survives into later tests and later runs against the same database.

It is a pre-existing test-isolation defect. **This package changes
payroll**, so check it properly rather than dismissing it: recreate
`ems_pro_test` and run the file alone. If it passes on a fresh
database, it is not yours — name it and move on.

## S7. Database work the agent owns

Recreating `ems_pro_test` is routine. **Never drop the dev database
`ems_pro`** — it holds tables from unmerged branches. If `alembic
check` reports drift from an unmerged branch, point alembic at the
freshly recreated test database and run the gate there, and say so.

## S8. Leave a handoff note, then compact

Append to `PACKAGE_LOG.md`, under 20 lines:

```
## Package 8 — Six-step pay run
Branch: feat/payrun-08-six-steps     Cut from: <main | previous branch>
Status: pushed green | pushed with known flake | stopped
Commits: <hash> <one line> (one per commit)
Suite: <final line of the run>

New shared code others must use, not rebuild:
- frontend/src/shared/components/OverrideField.tsx — the override contract
- frontend/src/shared/components/ImportWizard.tsx — 3-step Excel import
- frontend/src/shared/components/StepGate.tsx — gated step cards (performance cycle reuses this)
- <anything else you added>

Decisions the next package inherits:
- <one line each>

Known problems left open:
- <one line each, or "none">
```

Name every shared component with its path. Package 9 must find
`StepGate` and `ImportWizard`, not build a second one. Never write a
secret or a URL with credentials. Commit it with your last commit.

Then run `/compact`.

## S9. Never stop to ask. Write it down and keep going.

Neha may be asleep. A question that waits costs a night.

**First: do not raise a blocker you can settle yourself.** Anything in
the code, in this file, in `PAYRUN_SPEC.md`, `PAYROLL_SPEC.md`,
`DECISIONS.md` or `UI_REBUILD_SPEC.md` is yours to read. **Check
`DECISIONS.md` before raising anything — it answers thirteen questions
that used to be open.**

When you genuinely cannot settle it, append to `BLOCKERS.md`:

```
## B<n> — package 8 — <one-line question>
Raised: <date>
Blocking: <what cannot be finished without an answer>
Tried: <what you read or ran to answer it yourself>
Options:
  A. <option> → <consequence>
  B. <option> → <consequence>
Chose: <A or B> — PROVISIONAL
Reason: <one line>
Undo: <exactly how to reverse this>
Status: OPEN
```

**Reversible** — a name, a layout, which permission key fits. Take the
most reasonable reading, mark it PROVISIONAL, carry on. Write the
`Undo:` line properly.

**Irreversible** — a migration that drops or renames a column, deleting
data, anything that changes another package's shape. Write
`Chose: none — STOPPED`, finish what does not depend on it, push what
is green.

Never stop the whole run for one blocker. Stop only the part that
cannot proceed.

## S10. At most three full-suite runs. Three must be green.

You get **three runs, maximum**. S10 overrides S6 where they differ.

**Run 1 — the gate.** Green → push.

If it fails, triage with S6 first. Fix what is genuinely yours.

**Before run 2, always recreate `ems_pro_test`.** Not optional. CI
starts from an empty database every run; your local one does not.

**Run 2 — fresh database plus your fixes.** Green → push.

**Run 3 — the last one.** It must be green.

**If run 3 is not green: do not push.** Append to `BLOCKERS.md` with
every failing test by name and what you ruled out. Stop this package.

**Every run must follow either a fix you made or a fresh database.**
Never spend 19 minutes to see whether a failure happens again.

Say in your reply how many full runs you used and what changed before
each.
