# PACKAGE 9 — PAYROLL OUTCOME, PAYMENTS, PAYSLIPS AND THE DASHBOARD

Read this whole file before you touch anything.

Package 8 built the six-step run up to Finalize. This package builds
**everything after Finalize**, plus the two screens payroll has never
had: the HR dashboard and the employee's own view of their pay.

**Spec:** `PAYRUN_SPEC.md` P49–P54, `PAYROLL_SPEC.md` L21–L44.
`DECISIONS.md` D2 and D3 answer the two questions that used to be
open. **All three are settled. Do not redesign anything in them.**

**Branch: `feat/payroll-09-outcome`**

---

## BEFORE YOU START

Read `PACKAGE_LOG.md`. Package 8 added three shared components and you
**must use them, not rebuild them**:

| Component | Use it for |
|---|---|
| `frontend/src/shared/components/ImportWizard.tsx` | every bulk upload in this package |
| `frontend/src/shared/components/OverrideField.tsx` | any corrected figure |
| `frontend/src/shared/components/StepGate.tsx` | do not need it here, but do not duplicate it either |

Also already built and reusable: `SavedViews.tsx`, `savedViewRules.ts`,
`PeopleCountLink.tsx`, `Can.tsx`, `useCan.ts`, `useCanEdit.ts`,
`Drawer.tsx`, `PageHeader.tsx`, the design-system primitives in
`frontend/src/shared/ui/`.

Backend already there: `PayrollRunPayment` (per-employee lines with an
encrypted account number), `/payroll/runs/{id}/payment-file`,
`/payroll/runs/{id}/payments`, `/payroll/runs/{id}/send-payslips`,
`/payroll/payslips/*`. **Extend these. Do not write parallel
endpoints.**

---

## PART A — THE PAYROLL OUTCOME SECTION (P49)

Replaces the Run Payroll section once a period is finalized.

Two links at the top: **View Pay Register** and **Manage PaySlip**.
Then one block per outcome:

- **Employee Payables** — Bank Transfer · Cheques · Cash · Total, with
  a **Manage Payments** link
- **Income Tax / TDS** — amount payable · number of employees
- **One block per statutory contribution**, each with a **View
  Summary** link

**The contribution blocks are country-driven.** Read the company's
configured statutory components, exactly as package 8 does for step 6.
India shows PF with Employee Share, Employer Share and Other Charges,
plus Professional Tax. Another country shows its own. **No hardcoded
list of blocks.**

---

## PART B — MANAGE PAYMENTS (P50–P52)

### B1 — The choice screen

Opens as `Employee Payables — <MON YYYY>`, showing **Salaries to be
batched** (amount and employee count) and the question *How do you
want to pay pending Salaries to employees?* with two radio cards:

| Pay all pending Salaries at once | Pay pending Salaries in Batches |
|---|---|
| for sufficient funds | for limited funds, pay some now |
| single bank transfer statement per bank | separate statement per batch |
| cheque and cash summaries generated | cheque and cash summaries per batch |

Button: **Create Payment Batch**.

### B2 — Create Payment Batch

A side panel: **Batch Name** · **Description** · **Account Number**
(a dropdown of the company's own bank accounts) · **Bank Name** and
**IFSC/routing code**, both **auto-filled and read-only** from the
chosen account. Cancel / Next. Next selects which employees go in the
batch.

**Never render a full bank account number.** Show the last four only,
as the rest of this repository does. The stored value stays encrypted.

### B3 — The batch list

A left-hand list of batches, each showing its name, employee count and
a status chip — `NOT PAID` or `PAID`.

The selected batch shows Total Amount · Employees · Account Number ·
Bank Name · IFSC, with **Download**, **Mark as Paid** and an overflow
menu (edit, delete). Two tabs: **Payment Instructions** and
**Employees**. Payment Instructions lists each destination bank with
Name · Amount · Employees · **Download: EXCEL | PDF**.

### B4 — Mark as Paid is the point of no return

`POST /payroll/runs/{id}/batches/{batch_id}/mark-paid` must, in one
transaction:

1. set the batch to paid, with actor and timestamp
2. **close the unlock window for the whole period** if the company's
   `unlock_window` is `until_paid` (D1, built in package 8)
3. write an audit entry

After this, `POST /payroll/runs/{id}/unlock` returns 409 naming the
batch that closed it. Test this both ways: unlock works before, is
refused after.

A new model is needed: **`payroll_payment_batches`** — `run_id`,
`name`, `description`, `company_bank_account_id`, `status`,
`total_amount`, `marked_paid_by`, `marked_paid_at`. `TenantBase`, RLS
policy in the same migration. Plus a join table or a nullable
`batch_id` on `PayrollRunPayment` — prefer the column, it is simpler
and a payment belongs to at most one batch.

---

## PART C — MANAGE PAYSLIPS (P53)

Title `Payslips — <MON YYYY>`. Note: *Here you can release payslips
for employees and download the payslips.* Banner: *Payslips can only
be sent to active employees. Employees who are relieved will not
receive Payslips.*

Filters: Business Unit · Department · Location · Search.

Bulk actions on checkbox-selected rows: **Release Payslips** · **Hold
Back Payslips** · **Send Payslips by email** · **Generate**, with a
total count.

Columns: Employee Number · Employee Name · Business Unit · Department ·
Location · Month · **Payslip Released** (Yes/No) · **Email Sent**
(Yes/No) · Actions.

**Releasing** makes the payslip visible on the employee's own My
Payslips page. **Hold Back** is its exact opposite and hides it again.
Both are bulk, both audited.

### C1 — SMS and WhatsApp (D2)

Payslip delivery is a **channel interface**, not a hardcoded email
call. Implement:

```
class PayslipChannel(Protocol):
    key: str                 # "email" | "sms" | "whatsapp"
    def is_configured(self, company_id: UUID) -> bool: ...
    def send(self, ...) -> DeliveryResult: ...
```

Email is implemented. SMS and WhatsApp are registered channels whose
`is_configured` returns False because no provider exists yet.

**The UI renders a bulk-action button per channel that reports itself
configured, and nothing for the others.** No greyed-out WhatsApp
button — Rule 14. When a provider is added later, the button appears
with no UI change.

### C2 — Releasing closes the unlock window

Same as B4: releasing a payslip under `until_paid` closes the period
for unlocking. Same transaction, same audit, same test both ways.

---

## PART D — PAY REGISTER (P54)

A downloadable sheet of the whole period, one row per employee, every
component as a column. It carries **any warning raised during the
run** — for example that the actual tax payable differs from the
amount deducted because of an override. Export as Excel.

---

## PART E — THE PAYROLL DASHBOARD (L22)

**This screen does not exist in any form today.** It is the main thing
this package adds.

Route it under the payroll area. Scoped by **pay group**, filterable
by **business unit, department and location** — and **every number on
the page respects the filter**.

**Band 1 — This period.** The current pay period, its dates, its
state, how far through the six steps it is with a link into the run,
and beside it: employees in the run, payroll processed `x / y`, and
the Total Payroll Cost equation.

**Band 2 — What is waiting on you.** A row of counts, each a link,
**zero shown as zero**:

- salaries that cannot process
- claims awaiting approval
- expense bills awaiting approval
- F&F settlements due this period
- employees on hold
- declarations awaiting proof verification
- **overrides entered this period**, so they can be reviewed before
  finalizing

**Band 3 — Cost over time.** Total payroll cost by month for the last
twelve periods as a line, with **headcount overlaid** so cost per head
is readable.

**Band 4 — Where the money goes.** For the selected period: cost split
by **department**, by **location**, by **business unit** — one chart
with a switchable dimension; the earnings / deductions / contributions
split; and the statutory contribution breakdown, **driven by
configuration**.

**Band 5 — Movement.** Biggest month-on-month changes employee by
employee, with the reason — **reuse the net-salary-review endpoint
package 8 built, do not write a second one**. Plus joiners and leavers
in the period.

**Band 6 — Statutory liabilities.** What is owed, to whom, by when,
for this period: each configured component with its amount, number of
employees and due date. Overdue in red.

**Rules for the whole dashboard:**

- every figure computed by the backend (Rule 13) — no arithmetic in
  the browser, including the chart series
- every chart clicks through to the rows behind it
- **read-only.** It reports and routes; it changes nothing. Actions
  happen on the screen it links to
- nothing hardcoded to one country
- behind `payroll.dashboard` at `view`, scope `org`

If this repository has a charting library already in use, use it. If
not, pick one, add it in its own commit, and say which and why.

---

## PART F — THE EMPLOYEE'S PAYROLL (L35–L44)

Under My Space. **Never shows a company figure or another employee.**

**F1 — My payslips.** `MyPayslipPage` exists. A month whose payslip has
not been released shows as **"not yet released"**, not as missing.
That one line stops a support ticket.

**F2 — My pay, explained (L37).** The highest-value thing in this
package for employees, and it is cheap because the backend exists.

For the current month: the earnings, the deductions, the
contributions, and **why this month differs from last month** —
**reuse `GET /payroll/runs/{id}/compare/{employee_id}` from package
8**, scoped so an employee may only ever request their own.

An employee who can see "two days loss of pay, −₹2,667" does not ask
HR.

**F3 — My salary structure.** The annual package broken into its
components, read-only, with a plain-language note on what each is.

**F4 — My loans and advances (D3).** The recovery schedule package 8
built, shown to the employee: total, instalment, recovered to date,
**outstanding**, and which payslip each deduction appeared on. If the
net-pay floor reduced an instalment, say so on the row — the employee
should not have to work out why less came off.

**F5 — My bank account.** The employee maintains their own. A change
**never alters a payment line already written for a finalized run**.
Add a test for that.

**F6 — Nothing here is overridable by the employee.** The override
contract is HR's. Employee inputs are requests and follow an approval
path.

---

## PART G — MUTATION TESTING ON THE MONEY CODE

**Neha's instruction: she is not going to test the backend by hand.
She needs to be able to say she is confident in it.** A passing test
suite does not give that — a test that calls a function and asserts
nothing passes too.

`mutmut==3.10.0` is already installed and `scripts/package_gate.sh`
already has a `--mutmut` path, currently hardcoded to one identity
file. **Use it properly here.**

**G1 — Make the mutmut target configurable.** Change
`scripts/package_gate.sh` so the paths and tests come from arguments
or environment variables rather than being fixed to
`app/modules/identity/service.py`. Keep the existing default so
nothing that calls it today breaks. Own commit.

**G2 — Run mutation testing on the money code you add.** Specifically:

- the payment batch service — totalling, marking paid, and the
  unlock-window closure
- any function that sums, splits or rounds money in this package

Run it as:

```
TZ=UTC venv/bin/mutmut run --paths-to-mutate=<your file> \
  --tests-dir=<your test file> --max-children 1
TZ=UTC venv/bin/mutmut results
```

One worker — the tests share a database.

**G3 — Kill the survivors that matter.** A surviving mutant means a
line could be changed and no test notices. For money code that is a
real hole.

For each survivor, do one of two things and **say which in your
reply**:

- **write the test that kills it**, or
- **explain why it does not matter** — for example a mutated log
  string, or a boundary that cannot be reached

Do not just report a score. A number with no decision behind it tells
Neha nothing.

**G4 — Report it plainly.** In your reply and in `PACKAGE_LOG.md`:
how many mutants, how many killed, how many survived, and what you
did about each survivor.

**This does not count against your three full-suite runs.** Mutation
testing runs against one file and its own test file, not the suite.

---

## PART H — THE SCREENS MUST LOOK FINISHED

Neha has said more than once that the screens must be **visually
good**, not only functional. This is an acceptance criterion.

**H1 — Use the design system.** `frontend/src/shared/ui/` has tokens
and 11 primitives from WP46. **No inline styles, no raw colours, no
one-off spacing.** If a primitive is missing, add it there rather
than styling in place.

**H2 — Every state is designed, not just the happy one.** For each
screen in this package: loading, empty, error, and a long list that
scrolls. An empty dashboard band says what would appear there, not
nothing.

**H3 — Numbers are readable.** Money is formatted with the company's
currency and separators. Large figures do not overflow their card.
Negative movement is red, positive is green, and that is the only
thing colour carries — never colour alone for meaning.

**H4 — Every popup and form is finished.** Titles, a close control,
keyboard escape, focus landing on the first field, buttons in a
consistent order and position, and errors shown on the field rather
than only at the top.

**H5 — The dashboard reads at a glance.** Six bands with clear
headings, consistent card heights within a row, and charts with axis
labels and a legend. If a chart needs a paragraph to interpret, it is
the wrong chart.

**H6 — Look at it before you push.** Build the frontend and open the
screens. A screenshot in your reply of the dashboard and of Manage
Payments is worth more than a paragraph claiming they are fine.

---

## RULES THAT APPLY TO EVERY LINE

- `company_id` from the verified JWT only
- money is `Decimal` with explicit `ROUND_HALF_UP`, never float
- services raise `AppError` subclasses, never `HTTPException`
- services own the commit; repositories never commit
- another tenant's resource returns **404, not 403**
- never log or return a password, token, full bank account number or
  tax identifier
- every tenant table inherits `TenantBase` and gets its RLS policy in
  the **same** migration
- **Rule 13** — never display a figure the backend did not compute
- **Rule 14** — a control either does the thing or it is not rendered
- permission-driven rendering per A1 of `UI_REBUILD_SPEC.md`
- no heredocs, no `python -c`

---

## WHAT DONE LOOKS LIKE

1. A finalized period shows Payroll Outcome with country-driven
   contribution blocks.
2. A payment batch can be created against a company bank account, its
   statement downloaded as Excel and PDF, and marked paid.
3. **Marking a batch paid closes the unlock window**, and
   `POST .../unlock` then returns 409 naming the batch. Tested both
   ways.
4. Payslips can be released and held back in bulk; email appears as a
   channel, SMS and WhatsApp do not, because no provider is
   configured.
5. The payroll dashboard loads with all six bands, respects the
   filter, and every chart clicks through.
6. An employee opens **My pay, explained** and sees why this month
   differs from last, with no company figure anywhere on the page.
7. Isolation tests: another tenant's batch, payslip release, dashboard
   figure and compare row each return 404.
8. **The self-check in `CC_OVERNIGHT_2.md` passes** — in particular,
   every new screen is reachable from a route, with the import chain
   shown.

---

## S1. Which branch to cut from

This package's branch: **`feat/payroll-09-outcome`**

The package before this is **package 8, `feat/payrun-08-six-steps`**.

1. `git fetch origin`, then
   `git branch -r --merged origin/main | grep payrun-08-six-steps`
2. **If merged** — cut from `origin/main`. Expected.
3. **If not merged** — cut from `feat/payrun-08-six-steps` and say so.
   You depend on its three shared components and its compare endpoint,
   so you cannot cut from a main that lacks them.
4. Never rebase a branch something is stacked on. If a rebase looks
   necessary, **stop and say so**.

Create the branch without `git checkout`, `switch`, `restore`, `reset`
or `stash`.

## S2. Finish the job

Carry this package through to a **green full suite**, then push.

**Local database problems are yours.** Drop and recreate the **test**
database `ems_pro_test`, run `alembic upgrade head` on dev, re-stamp a
database whose revision disagrees with its tables. Do it; do not ask.

**Never:** touch `.env`, print or log a secret, run `git checkout` /
`switch` / `restore` / `reset` / `stash`, force-push.

## S3. Push when green, then merge

1. `scripts/preflight.sh` once
2. **Run the seven self-checks in `CC_OVERNIGHT_2.md`** and answer them
   in your reply with evidence
3. Only when both pass: `git push -u origin feat/payroll-09-outcome`
4. `gh pr create --fill --base main --head feat/payroll-09-outcome`
5. Wait for CI. **Green on both jobs → merge it:**
   `gh pr merge <n> --squash --delete-branch`
6. **Red, or any self-check failed → leave the PR open**, write why in
   `PACKAGE_LOG.md`, move on

Report the final line of the suite, the PR number, and whether you
merged.

## S3a. If your usage limit runs out mid-package

It will. When it renews you come back with no memory of this work.
**Do not start over and do not guess.**

Find out where you stopped, from the repository:

```
git branch --show-current
git log origin/main..HEAD --oneline
git status --short
ls -lt *.md | head -20
```

Then re-read `CONTINUE.md`, `BLOCKERS.md` (**anything marked
ANSWERED is an instruction to you — act on it first**),
`PACKAGE_LOG.md` and this prompt. Compare what is committed against
what this file asks for, and list what is left.

Open your first reply with one line: *"Resuming package 9. Committed
so far: X. Still to do: Y."* Then finish this package before starting
anything else.

Never restart a package `PACKAGE_LOG.md` shows as merged, and never
throw away uncommitted work on disk because you do not remember
writing it — read it first, it is yours.

## S4. What happens next

Package 10 — the performance cycle and the three forms. It has **no
prompt file**; `CC_OVERNIGHT_2.md` says how to start it from
`ROADMAP.md` and `PERFORMANCE_SPEC.md` sections 38–47 if you have
capacity. Start it in a **cleared** conversation.

## S5. Commit count

Four or five commits is the guide — outcome, payments, payslips,
dashboard, employee pages are natural parts. One pull request.

## S6. One full run. Do not re-run the suite to chase a failure.

The suite is around 3,500 tests, about 19 minutes. Run it **once**. If
it fails, triage first:

```
git diff --stat main..HEAD -- app alembic tests
```

Empty means the failure is not yours. Then, each under a minute: run
the failing file alone; run it after its predecessors; recreate
`ems_pro_test` and run it again. If all three pass, **name the failure
in your reply, say what you ruled out, and push.**

### Known pre-existing flake

`tests/integration/test_config_effects_attendance.py::test_locale_date_format`
— *"No EPF rate is in force on 2026-11-01"*. Caused by
`committed_rates` rows in `test_5_4_payroll_runs.py` surviving into
later tests. **This package touches payroll**, so check it properly:
recreate `ems_pro_test`, run the file alone. If it passes on a fresh
database, name it and move on.

## S7. Database work you own

Recreating `ems_pro_test` is routine. **Never drop `ems_pro`.** If
`alembic check` reports drift from an unmerged branch, point alembic
at the fresh test database and say so.

## S8. Handoff note, then compact

Append to `PACKAGE_LOG.md`, under 20 lines:

```
## Package 9 — Payroll outcome and dashboard
Branch: feat/payroll-09-outcome      Cut from: <main | package 8 branch>
Status: merged | pushed, PR open | stopped
PR: #<n>                             Suite: <final line>
Self-check: <pass, or which of the seven failed>

New shared code others must use, not rebuild:
- <path> — <one line>

Decisions the next package inherits:
- <one line each>

Known problems left open:
- <one line each, or "none">
```

Never write a secret or a URL with credentials. Commit it with your
last commit. Then `/compact`.

## S9. Never stop to ask

Neha is asleep. **Check `DECISIONS.md` before raising anything** — it
settles thirteen questions. Then `ROADMAP.md`, the module spec,
`PACKAGE_LOG.md`.

When you genuinely cannot settle it, append to `BLOCKERS.md`:

```
## B<n> — package 9 — <one-line question>
Raised: <date>
Blocking: <what cannot be finished>
Tried: <what you read or ran>
Options:
  A. <option> → <consequence>
  B. <option> → <consequence>
Chose: <A or B> — PROVISIONAL
Reason: <one line>
Undo: <exactly how to reverse this>
Status: OPEN
```

**Reversible** — take the most reasonable reading, mark PROVISIONAL,
carry on, write the `Undo:` line properly. **Irreversible** — a
migration that drops or renames a column, deleting data — write
`Chose: none — STOPPED`, finish what does not depend on it, push what
is green.

Never stop the whole run for one blocker.

## S10. At most three full-suite runs. Three must be green.

**Run 1 — the gate.** Green → self-check → push → PR → merge.

If it fails, triage with S6. Fix what is yours.

**Before run 2, always recreate `ems_pro_test`.** Not optional — CI
starts from an empty database every run; your local one does not.

**Run 2 — fresh database plus fixes.** Green → push.

**Run 3 — the last one.** Must be green. **If it is not: do not push
and do not merge.** Write every failing test by name in
`BLOCKERS.md`, stop this package, move to the next.

**Every run must follow either a fix you made or a fresh database.**

Say how many full runs you used and what changed before each.
