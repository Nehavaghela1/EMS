# PAY RUN SPEC — the six-step run, end to end

Written by Claude for Neha, 19 December 2026.

**Source.** Neha's own gap document (`All about EMS`, row "Payroll runs"),
the full English transcript of the Keka "Processing Payroll in 6 Simple
Steps" webinar, and 18 screenshots of the actual screens. Where the
transcript and a screenshot disagreed, the screenshot won. Nothing in
this file is guessed; anything still unknown is in Part G.

**What this is not.** This is a functional spec. We are not copying
Keka's visual design. We are matching the *process*, because that
process is the industry standard for an HRMS pay run and Neha has
decided EMS follows it.

---

## PART A — CROSS-CUTTING RULES

These apply to every screen below. Fix the rule once and dozens of
items close.

**P1 — Six steps, one gate.** The run has exactly six steps. Each is a
card on the Run Payroll page. **Finalize Payroll is disabled until all
six are marked complete.** No other condition enables it. A disabled
Finalize button must say why on hover.

**P2 — A step is complete only when its last sub-step is saved.** Each
step opens a modal with numbered sub-steps across the top. The user
moves with **Save & Continue**; **Back** returns. Saving the last
sub-step marks the whole step complete and closes the modal.

**P3 — A completed step shows a green tick plus "Last changed on
&lt;date time&gt; by &lt;name&gt;".** An untouched step shows "No action
taken" in grey. The header shows "N of 6 steps completed" with a
progress bar.

**P4 — A completed step is still editable.** Until the run is
finalized, reopening any step and changing something is allowed and
does not clear the tick.

**P5 — Nothing is in the figures until Preview Run Payroll.** Any
change to an employee's money — a bonus, a revision, an override, an
added bank account, an LOP adjustment — is stored when saved but is
**not reflected in the run's totals** until Preview Run Payroll is
clicked again. The page must state this plainly, and show "Last
Preview Run on &lt;date time&gt; by &lt;name&gt;".

**P6 — Rule 13 holds everywhere.** Never display a money figure, a day
count or a percentage the backend did not compute. Final LOP, % change,
totals, contributions — all computed server-side and returned. The
frontend does no arithmetic.

**P7 — Rule 14 holds everywhere.** A control either does the thing or
it is not rendered. No disabled-looking buttons that do nothing, no
"coming soon".

**P8 — Every list that can take one row can take many.** Wherever a
sub-step lets the user act on one employee, it must also offer
**+ Add Employee** (single, searchable) **OR Import** (bulk, Excel).
These are a pair, side by side, with the word "OR" between them.

**P9 — One import wizard, reused.** The Excel import is a single shared
component with three sub-steps: **Upload Template → Match Columns →
Preview Data**. It shows a Download Excel Template link, numbered
instructions on the left, and the required-columns note on the right.
Re-importing the same sheet with changed values overwrites the previous
import. Build this once; LOP, bonuses, ad-hoc payments, ad-hoc
deductions and overrides all use it.

**P10 — Overrides are scoped to one period.** An override entered
inside a run applies to **that pay period only** — it never changes the
employee's standing configuration. The screen must say so. Every
override requires a **comment**, and can be deleted from the same
screen.

**P11 — Nothing hardcoded to one country.** PT, ESI, TDS and LWF are
Indian. Step 6 renders **one sub-step per statutory component
configured for that company's country**, read from the statutory
configuration. India gets PT, EPF, ESI, TDS, LWF; UAE gets GPSSA; a
country with none gets a step with nothing to do, which auto-completes.
The step's title is generated from the component list, not written in
code. Same for the KPI breakdowns in P12 and the Payroll Outcome
sections in Part E.

**P12 — Permission-driven, per A1 of `UI_REBUILD_SPEC.md`.** The whole
pay run sits behind `payroll.runs`. `operate` can run and finalize;
`configure` can also change pay groups and statutory setup; `view` sees
the run read-only with every action control absent, not disabled. A
user with `none` never sees the page or its nav entry.

---

## PART B — THE RUN PAYROLL PAGE (the shell)

**P13 — Pay group selector.** A dropdown at the top naming the pay
group (default: "Default pay group"), with the company name beneath. A
company may have more than one pay group; the whole page is scoped to
the selected one.

**P14 — The month strip.** A horizontal, scrollable strip of pay
periods, each showing the month, year, the period dates, and one of
five states:

| State | Meaning |
|---|---|
| `NO DATA` | before the company started on EMS |
| `COMPLETED` | finalized |
| `PENDING` | a past period not yet finalized |
| `CURRENT` | the period now in progress |
| `UPCOMING` | future |

Selecting a period loads the whole page for it. The selected period is
marked with a caret beneath it.

**P15 — The period summary band.** Below the strip, for the selected
period:

- **Total Employees** with up/down arrows showing joiners and leavers
- **Calendar Days** in the period
- **Payroll Processed** as `x / y employees`
- **Total Payroll Cost = Employee Deposit + Total Deductions + Total
  Contributions** — rendered as that equation, with `=` and `+` signs
  between the four figures
- Each of the four shows the previous month's figure beneath, coloured
  green for up and red for down

**P16 — The KPI breakdown tooltips.** Hovering Total Deductions shows a
breakdown panel; hovering Total Contributions shows another. The lines
in each are the configured statutory components for the country plus an
"Other" line — not a fixed list (P11).

**P17 — The six cards.** Two columns, three rows, in this order:

| | |
|---|---|
| 1 Leaves, Attendance & Daily Wages | 2 New Joinees & Exits |
| 3 Bonus, Salary Revisions & Overtime | 4 Reimbursement, Adhoc Payment, Deduction |
| 5 Salaries on Hold & Arrears | 6 Override (&lt;statutory components&gt;) |

**P18 — The three buttons**, beneath the cards, in this order:
**Preview Run Payroll** · **Review all employees** · **Finalize
Payroll**. Above them, the "Last Preview Run on …" line from P5.

**P19 — The activity rail.** A right-hand column listing who did what
and when, newest first: who viewed or updated which step, who ran a
preview, who finalized, and any aborted finalization in red. This reads
from the existing audit log.

**P20 — After finalization the Run Payroll section collapses** to a
single row showing a **FINALIZED** badge, "(on &lt;date time&gt; by
&lt;name&gt;)", and an overflow menu. The Payroll Outcome section
(Part E) expands in its place.

---

## PART C — THE SIX STEPS

### Step 1 — Leaves, Attendance & Daily Wages

Modal title: `Leave, Attendance & Daily Wages: &lt;MON-YYYY&gt;`.
Four sub-steps.

**P21 — 1 Leave Applied.** Banner: *All leave (approved or pending)
that falls under this payroll cycle month will be displayed here.*
Columns: Employee (name + code) · Date (range + day count) · Total Days
· Leave Type · Status · Approver · Actions. **Approve** and **Reject**
buttons act on checkbox-selected rows. Searchable, paginated. Approving
here is the same action as approving in the leave module and writes the
same audit entry.

**P22 — 2 No Attendance.** Banner: *Employees with 'No Attendance' on
any day of the month can be seen below. Admin can take relevant action
for such no attendance days.* Columns: Employee · Date · Total Days ·
Leave Type · Actions (overflow). Default both middle columns to "No
action taken". The action lets the admin **deduct a specific leave
type** from that employee's balance, **change the leave type**, or
**mark it unpaid (LOP)**.

**P23 — 3 LOP Summary.** Banner: *All employees' LOP summaries for this
month will be displayed below. Admin can override LOP days, if
required.* Controls: **+ Add Employee** OR **Import LOP Days** (P8, P9).
Columns:

| Column | Behaviour |
|---|---|
| Employee | name + code |
| Actual LOP | system-computed, read-only |
| LOP Adjustment | free input, may be negative |
| Final LOP | **computed by the backend** from the two (P6), read-only |
| Comment | free text |

Setting adjustment so Final LOP is 0 means "do not deduct LOP this
month"; setting it higher means deduct more. The import needs Employee
Number and Loss-of-pay days; re-importing overwrites.

**P24 — 4 LOP Reversal.** Reverses LOP **deducted in an earlier,
already-finalized period** — the employee came back and applied for
leave, or the deduction was wrong. Same shape as P23: Add Employee or
Import, with the earlier period named and the number of days to
reverse. The reversed amount is paid in the current period and appears
under Arrears (P34).

### Step 2 — New Joinees & Exits

Modal title: `Employee Changes: &lt;MON-YYYY&gt;`. Three sub-steps.

**P25 — 1 New Joinees.** Banner: *All the employees for whom payroll is
enabled and whose date of joining falls under this month will be shown
here.* Columns: Employee · Date of Joining · No. of Working Days ·
Salary · **Pay Action** (dropdown) · Comments. Each row expands to show
Regular Salary · Payable Days (`x of y`) · Salary This Month · Salary
Action · **Documents**.

**Pay Action** options: `Process as salary` · `Void` (do not pay at
all) · `Hold payout` · `Already paid`.

**Documents** lists any missing required record for that employee with
a red warning icon — bank account, tax identifier, whatever the country
config requires (P11). **A warning here does not block this step, but
it will abort finalization** (P40). That is deliberate and must be
visible, not buried.

**P26 — 2 Employee in Exit Process.** Anyone in the exit process whose
last working day falls in this period, with the same pay-action
treatment.

**P27 — 3 Full & Final Settlement.** Employees whose F&F is due to be
settled in this period, with the action for each. An F&F is settled in
the month selected while processing it — so an employee whose last day
is in June but whose F&F is processed with July's run is paid in July.
The screen must show which period an F&F will land in.

### Step 3 — Bonus, Salary Revisions & Overtime

Modal title: `Employee Salary Changes: &lt;MON-YYYY&gt;`. Four sub-steps.

**P28 — 1 Bonus.** Banner: *All pending bonuses to be paid (including
any past unpaid bonuses) will be shown here. New bonuses can also be
added using 'Import Bonuses'.* Columns: Employee · Payout Date · Bonus
Type · Amount · **Pay Action** · Comment. A bonus added anywhere in the
system with a payout date in this period appears here automatically.

**Pay Action** options:

| Option | Meaning |
|---|---|
| Pay | paid with this period's salary |
| Hold | not paid this period, stays pending |
| Void | never paid |
| Paid outside payroll | settled elsewhere, recorded only |
| **Partially paid** | pay part now |

**Partially paid** opens an amount **or** a percentage, plus a decision
on the remainder: **carry forward** (stays pending for a later period)
or **void**.

**P29 — 2 Salary Revision.** Any increase or decrease effective in this
period, listed automatically from the raises module.

**P30 — 3 Overtime Payment.** Overtime due this period, computed from
the employee's assigned overtime policy. Empty when no policy is
assigned — that is correct, not a bug.

**P31 — 4 Shift Allowance.** Same treatment, from the shift policy.
Overtime and shift allowance are optional per company.

### Step 4 — Reimbursement, Adhoc Payment, Deduction

Modal title: `Reimbursement, Adhoc Payment, Deduction: &lt;MON-YYYY&gt;`.
Four sub-steps.

**P32 — 1 Salary Component Claim.** Banner: *All pending or approved
claims (both reimbursable and reimbursement) that are supposed to be
paid in this month will be displayed here.* Columns: Employee ·
Component Name · Component Type · Claim Amount · Status ·
Approved/Payable Amount · Approved On · Action. These are the
claimable components of the employee's own salary structure.

**P33 — 2 Expenses.** Expense claims where the employee submitted
bills, plus advance settlements and cash advance requests.

**P34 — 3 Adhoc Payments.** One-off payments for this period only — an
incentive, a one-time allowance. Add Employee or Import (P8). Fields:
employee, payment type (from the configured ad-hoc component list),
amount. Also offers **Import from previous month**, which copies the
same ad-hoc payments that ran last period.

**P35 — 4 Adhoc Deductions.** The mirror of P34, plus a **recovery
schedule**, because a real deduction is often too large for one month.
Columns: Employee · Deduction Type · Total Amount · **Deduct This
Period** (value or %) · **Remainder** (carry forward / waive) ·
Recovered To Date · Outstanding · Origin · Comment.

A deduction with an outstanding balance reappears by itself next period
until it reaches zero, exactly as a pending bonus does. **Net pay may
not fall below the configured floor** — if an instalment would breach
it, the system reduces it, carries the rest forward and says so on the
row. The payslip shows the recovery line with the remaining balance.
See L52–L55 in `PAYROLL_SPEC.md`.

### Step 5 — Salaries on Hold & Arrears

Modal title: `Salary on Hold & Arrears: &lt;MON-YYYY&gt;`. Three sub-steps.

**P36 — 1 Salary Processing on Hold.** Banner: *In case of employees
who are absconding or are on uninformed leave, you might want to
hold/stop the processing of their salary. Use the "Salary processing on
hold" option to stop/hold the processing of salary for selected
employees. They will also be excluded from &lt;statutory&gt; calculation
and will only be considered if you decide to process their salary in
the future.* **Nothing is computed for this employee at all** — no
statutory contributions, no tax, no gross. Add Employee; columns
Employee · Pay Period · Amount · Pay Action · Comment · Action.

**P37 — 2 Salary Payout on Hold.** Different from P36 and the
difference must be stated on screen. The salary **is** fully processed —
contributions, tax, gross, net all computed and recorded — but **the
payment is not made** this period. It is released in a later period as
arrears.

**P38 — 3 Arrears.** Arrears arise two ways, and both must be listed
with which one applies:

1. a **back-dated salary revision** — revised in June but effective
   from April, so April and May underpayment is paid now
2. a **previously held payout** (P37) now being released

An already-finalized period is never reopened to change it; the
difference is always paid forward as arrears.

### Step 6 — Override (statutory components)

Modal title: `Override (&lt;components&gt;): &lt;MON-YYYY&gt;`, one
sub-step per configured component (P11).

**P39 — Each override sub-step.** Banner: *All &lt;component&gt;
overrides that were added for this month will be shown here. New
overrides can be added as well from here.* **+ Add Employee**. Columns:
Employee Number · Employee Name · Gross Salary · Regular &lt;component&gt;
(system-computed, read-only) · &lt;component&gt; Override Amount ·
Override Month · Comment · Action (delete).

The override applies to this period only (P10). The comment is
**mandatory** — the system must refuse to save without it. Overriding a
tax figure to zero is permitted but the screen must carry a warning
that the liability is unchanged and the company remains responsible.

---

## PART D — PREVIEW, REVIEW, FINALIZE

**P40 — Preview Run Payroll.** Recomputes every employee's pay for the
period from everything saved in the six steps, and refreshes the
summary band (P15) and the pay register. This is the only thing that
makes a saved change visible in the figures (P5). It can be run any
number of times and is not destructive.

**P41 — Review all employees.** A modal with two sub-steps and
Continue / Back / Close.

**P42 — 1 Net Salary Review.** Banner: *View employee-wise comparison
of current months' salary and other components with previous months',
including reason of change in amount (if any).* Columns grouped under
the previous month and the current month:

| &lt;prev month&gt; | &lt;this month&gt; | | |
|---|---|---|---|
| Gross Pay · Payable Days · LOP Days | Gross Pay · Payable Days · LOP Days | % Change | Reason |

**Reason** is a plain-language list of what moved — `Loss of pay days,
Yearly Bonus, Webinar Allowance` — or `Processed for first time` for a
new employee. **Details → View Detail** opens P43.

**P43 — The compare drawer.** Title `COMPARE — &lt;employee&gt; —
&lt;prev month&gt; & &lt;this month&gt;`. One row per pay item: Pay Item ·
previous month · this month · Change · Change %. Every earning,
deduction and contribution, including ones that are new this month
(previous month shown as zero, change 100%). This is the screen that
answers "why is my salary different", so it must be complete, not a
summary.

**P44 — 2 Unprocessed Salaries.** Banner: *Employees whose salaries
can't be processed due to missing data, or any other discrepancies will
be displayed below. Admins are required to add the missing data, or fix
the discrepancies, before they can successfully run payroll for such
employees.* Columns: Employee · Month Name · Status · Error Message ·
**Logs**.

**Logs** shows a count — "2 Warnings" — and opens a popover listing
each warning as a **clickable fix link** that navigates straight to the
screen that fixes it ("Add bank details", "Add tax identifier"). Not a
description of the problem — a route to the fix.

**P45 — Finalize Payroll, blocked.** If anything in P44 is unresolved,
Finalize opens a modal titled **Confirm Payroll Finalization** showing
a red progress bar and: *Payroll processing aborted!* plus the
instruction to open Review All Employees → Unprocessed Salaries →
View details. One **Close** button. Nothing is written.

**P46 — The fix loop.** Fix the missing data on the employee's profile
→ **Preview Run Payroll again** (P5) → Review all employees → the
employee has moved from Unprocessed Salaries into Net Salary Review →
Finalize.

**P47 — Finalize Payroll, successful.** The same modal shows a green
bar and *&lt;MON-YYYY&gt; Payroll is successfully finalized.* with a
**Done** button. Finalization is **atomic** — every employee's pay for
the period is written in one transaction, or none is.

**P48 — After finalization the period is closed.** No step can be
reopened and no figure changed. Corrections are made in a later period
as arrears (P38). If a company needs to undo a finalization that is a
separate, permissioned, audited action — see Part G.

---

## PART E — PAYROLL OUTCOME AND POST-PAYROLL

**P49 — The Payroll Outcome section** replaces Run Payroll after
finalization. Two links at the top: **View Pay Register** and **Manage
PaySlip**. Then one block per outcome:

- **Employee Payables** — Bank Transfer · Cheques · Cash · Total, with
  a **Manage Payments** link
- **Income Tax / TDS** — amount payable · number of employees
- **One block per statutory contribution** (P11) — e.g. PF with
  Employee Share · Employer Share · Other Charges, each with a **View
  Summary** link

**P50 — Manage Payments, the choice.** Opens `Employee Payables —
&lt;MON YYYY&gt;` showing **Salaries to be batched** (amount and employee
count) and the question *How do you want to pay pending Salaries to
employees?* with two radio cards:

| Pay all pending Salaries at once | Pay pending Salaries in Batches |
|---|---|
| for sufficient funds | for limited funds, pay some now |
| single bank transfer statement per bank | separate statement per batch |
| cheque and cash summaries generated | cheque and cash summaries per batch |

Button: **Create Payment Batch**.

**P51 — Create Payment Batch.** A side panel: Batch Name · Description ·
**Account Number** (dropdown of the company's own bank accounts) ·
Bank Name and IFSC/routing code, both **auto-filled and read-only** from
the chosen account. Cancel / Next. Next selects which employees go in
the batch.

**P52 — Payment Batches.** A left list of batches, each with its name,
employee count and a status chip (`NOT PAID` / `PAID`). The selected
batch shows Total Amount · Employees · Account Number · Bank Name ·
IFSC, with **Download**, **Mark as Paid** and an overflow menu (edit,
delete). Two tabs: **Payment Instructions** and **Employees**. Payment
Instructions lists each destination bank with Name · Amount · Employees
· **Download: EXCEL | PDF**.

**P53 — Manage Payslips.** Title `Payslips — &lt;MON YYYY&gt;`. Note:
*Here you can release payslips for employees and download the
payslips.* Banner: *Payslips can only be sent to active employees.
Employees who are relieved will not receive Payslips.*

Filters: Business Unit · Department · Location · Search.
Bulk actions on checkbox-selected rows: **Release Payslips** · **Hold
Back Payslips** · **Send Payslips by email** · **Send SMS** · **Send
WhatsApp** · **Generate**, with a Total count.

Columns: Employee Number · Employee Name · Business Unit · Department ·
Location · Month · **Payslip Released** (Yes/No) · **Email Sent**
(Yes/No) · Actions.

Releasing makes the payslip visible on the employee's own My Payslips
page; holding back is its exact opposite and hides it again. Sending by
email attaches the PDF.

**P54 — Pay Register.** A downloadable sheet of the whole period, one
row per employee, every component as a column. It carries any warning
raised during the run — for example that the actual tax payable differs
from the amount deducted because of an override (P39). Export as Excel.

---

## PART F — WHAT EMS ALREADY HAS

Checked against the repo at `23094f4` on 19 December 2026. This is
mostly a **restructuring** job, not a new build.

**Already built (backend):**

| Piece | Where |
|---|---|
| `PayrollRun`, status enum, run types, idempotency | `app/modules/payroll/models.py:512` |
| `PayrollRunValidation` — the run gate log | `models.py:1097` |
| `PayrollRunPayment` — per-employee payment lines, encrypted account | `models.py:688` |
| Create / list / get a run | `POST,GET /payroll/runs`, `GET /payroll/runs/{id}` |
| **Readiness checks** | `GET /payroll/runs/readiness` → `PayrollReadiness{ready, checks[]}` |
| **Validation log + refresh** | `GET /payroll/runs/validations`, `POST /payroll/runs/validations/refresh` |
| Approve, payment file, payments, send payslips | `/payroll/runs/{id}/…` |
| Attendance lock / unlock for a run | `/payroll/runs/{id}/lock-attendance` |
| Ad-hoc payments and deductions | `/payroll/adjustments` + `/work-out` |
| Salary holds | `/payroll/holds`, `/holds/{id}/release` |
| **Statutory overrides** | `GET/PUT/DELETE /payroll/overrides` |
| Overtime policies | `/payroll/overtime` |
| Salary revisions | `/payroll/raises` |
| Reimbursements, tax worksheet, F&F | existing routers; `FnFPage.tsx` exists |

**Already built (frontend):** `PayrollRunPage.tsx` (1,982 lines),
`PayrollInputsPage.tsx`, `FnFPage.tsx`, `ValidationLog.tsx`,
`SlabPanels.tsx`, `MyPayslipPage.tsx`, `PayrollSetupPage.tsx`.

**What is genuinely missing:**

1. The **six-step wizard shell** itself — P13 to P20. `PayrollRunPage`
   today is one long page, not six gated cards.
2. **The gate.** `readiness` exists but is not wired to a Finalize
   button that stays disabled (P1).
3. **LOP Summary and LOP Reversal** (P23, P24) — no model, no endpoint.
4. **Bonus** with the five pay actions and partial payment (P28).
5. **Net Salary Review and the compare drawer** (P42, P43) — the
   month-on-month comparison with reasons does not exist.
6. **Payment batches** (P50–P52) — payments exist, batches do not.
7. **Manage Payslips** bulk screen (P53) — `send-payslips` exists as an
   endpoint; the screen with release / hold back / SMS / WhatsApp does
   not.
8. **The shared import wizard** (P9).
9. **Pay groups** (P13) — the run is company-wide today.
10. **The month strip** with five states (P14).

---

## PART G — DECISIONS AND OPEN QUESTIONS

**Decisions I have taken** (say so if either is wrong):

**D1 — Step 6 includes EPF.** Neha's gap document lists five components
(PT, EPF, ESI, TDS, LWF); the Keka screen shows four, without EPF. EPF
is exactly the kind of figure an admin needs to correct for one month,
so it is in. In any case P11 makes the list configuration-driven, so
this only decides India's default set.

**D2 — Step 6 is country-driven, not four fixed tabs.** Forced by
Neha's standing rule that nothing is hardcoded to one country. The
sub-steps, the KPI breakdowns and the Payroll Outcome contribution
blocks all render from the company's configured statutory components.

**Still open — Neha to answer:**

**Q1 — Un-finalizing a period.** The screenshots show an overflow menu
on the finalized Run Payroll row but never open it. Does EMS allow a
finalized period to be reopened, and if so who may do it? Default if
Neha does not answer: **no un-finalize**; corrections go forward as
arrears (P38), which is the safer and more auditable choice.

**Q2 — Drag and drop.** Neha mentioned it. There is none anywhere in
these pay run screens. Assumed to refer to the dashboard widgets, which
already have it. Confirm.

**Q3 — SMS and WhatsApp for payslips** (P53) need a provider. None is
configured in EMS today. Build the screen with those two actions
present but disabled behind a "not configured" state, or leave them out
until a provider is chosen?

**Q4 — The performance cycle.** Still outstanding from the earlier
round: the three performance transcripts cover the appraisal *template*
and its *settings*, not the 8-step *cycle*. Screenshots of the cycle
creation screen would close it.

---

## NEXT

`CC_PROMPT_08_PAYRUN.md` turns this into the Claude Code package, with
the standing rules S1–S10 appended as in the previous seven prompts.
Part F decides its shape: extend what exists, do not rebuild.
