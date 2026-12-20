# PAYROLL SPEC — the whole module

Written by Claude for Neha, 19 December 2026.

`PAYRUN_SPEC.md` covers the six-step run in detail. **This file covers
everything around it**: the two audiences, the override contract, the
rules that make the module fast for HR, the company-wide HR dashboard,
and the employee's own view — which is a different product, not the
same screens with buttons hidden.

---

## PART A — TWO AUDIENCES, ONE MODULE

**L1 — Payroll is two products sharing one engine.**

| | HR / Admin | Employee |
|---|---|---|
| Scope | the whole company | one person, themselves |
| Question | *is payroll correct and on time?* | *what am I paid, and why?* |
| Unit | the pay period | the payslip |
| Mood | an operations console | a clear statement |
| Volume | hundreds of rows, bulk actions | one row at a time |
| Risk | paying the wrong amount to many | not understanding their own pay |

**L2 — They never share a screen.** The employee's payroll pages are
written for one person and show no company figure, no other employee,
no aggregate. The HR pages are written for a company and never pretend
to be a personal view. We do not build one screen and hide controls.
This is A1 of `UI_REBUILD_SPEC.md` applied to the whole module.

**L3 — The manager sits between them** and gets a narrow slice: their
team's raises and their team's reimbursement approvals. No salary
figures for their reports unless the permission matrix grants it, and
never company totals.

**L4 — The employee dashboard is already good.** Do not redesign it.
Extend it per Part E. The HR payroll area is what needs building.

---

## PART B — THE TWO DESIGN PRINCIPLES

### B1 — Everything computed is overridable

**L5 — The override contract.** Any figure the system computes, HR can
correct. Everywhere this happens the shape is identical, and this is
one component built once:

| Element | Rule |
|---|---|
| System value | shown, **read-only**, labelled as system-computed |
| Override input | empty by default; blank means "no override" |
| Final value | **computed by the backend** from the two (Rule 13), read-only |
| Comment | **mandatory** — refuse to save without it |
| Who & when | captured automatically, shown on the row |
| Scope | states on screen whether it is this period only or standing |
| Undo | a delete control on the same row, restoring the system value |

**L6 — An overridden figure is marked wherever it appears afterwards** —
in the pay register, the payslip, the compare drawer, the reports — with
the comment reachable from the mark. A figure that quietly differs from
what the system computed is how payroll disputes start.

**L7 — An override never changes configuration.** Overriding an
employee's tax for March does not change their tax setup. Overriding
LOP does not change the attendance record. The underlying data stays
true; the override sits on top of it for one period.

**L8 — Overrides are audited without exception**, including deletions.
The audit entry carries the before value, the after value, the comment,
the actor and the period.

**L9 — Some things are never overridable** and the screen says so
rather than offering a control that will be refused: another tenant's
data, a finalized period's figures, and an employee's own bank account
by anyone but them (HR raises a request instead).

**L10 — Where a figure is overridable, so is the whole column.** If HR
can correct one employee's LOP, they can import a sheet of corrections
(P8, P9 in `PAYRUN_SPEC.md`). One-at-a-time is for exceptions; bulk is
for the real month.

### B2 — The module is built for speed, not for demos

**L11 — Bulk is the default, single is the exception.** Every list has
checkboxes, a select-all that respects the current filter, and the
actions that apply to a selection in a bar above the grid. A screen
where HR must click into 200 rows one by one is a defect.

**L12 — Edit in the grid, not in a modal.** Where a cell is a single
number, a date or a choice, it is edited in place. Enter commits and
moves down, Tab moves right, Escape cancels. The grid behaves like a
spreadsheet because that is what the person doing payroll is used to.
A modal is for something with several fields, not for one number.

**L13 — Import and export on every list.** Download the current view as
Excel; upload a sheet to change it. Same wizard every time (P9). The
template downloads already filled with the current rows, so HR edits
rather than types.

**L14 — Bring the fix to HR; never send them away.** When something
blocks progress, the message names the employee, says what is missing,
and gives a control that goes straight to the fix and comes back. "Add
bank details" is a link, not a sentence. After the fix, return the user
to where they were, with their filter intact.

**L15 — Nothing silently discards work.** Autosave drafts in every
wizard. Closing a modal with unsaved changes asks first. A failed save
keeps the input on screen with the reason on the field.

**L16 — Show what is waiting.** Every entry point carries a count of
what needs HR: claims to approve, salaries that cannot process, F&F
due, declarations pending proof. A count that is zero is shown as zero,
not hidden.

**L17 — Filters persist per user per screen** and are nameable as saved
views (A5 of `UI_REBUILD_SPEC.md`). HR who filter to one location every
month should not re-filter every month.

**L18 — Every row says who touched it last and when.** On lists, as a
column or in the row detail. On steps, in the card (P3).

**L19 — Long work reports progress.** Preview, finalize, import and
bulk send show a real progress bar and a result summary naming what
succeeded and what did not, per employee. Never a spinner with no end.

**L20 — One search for the module.** A single box that finds an
employee, a pay period, a batch or a claim, from anywhere in payroll.

### B3 — Everything connects; nothing is entered twice

*(Items L48–L56 were added after the first draft. The numbers are
labels, not an order — read this section in the position it sits.)*

**L48 — The run is a view, not a copy.** Every step of the pay run
reads **live** from records the rest of EMS already keeps. Nothing in
the run is a separate entry that HR has to make twice or reconcile
later. Add a bonus on an employee's pay page with a payout date in this
period and it is simply **there** in step 3 when HR opens it. This is
the single most important behaviour in the module.

**L49 — What flows into which step, by itself:**

| Entered elsewhere | Appears in |
|---|---|
| Leave applied or approved in the leave module | Step 1 — Leave Applied |
| A day with no attendance marked | Step 1 — No Attendance |
| LOP computed from attendance and leave | Step 1 — LOP Summary |
| An employee joining, exiting, or in F&F | Step 2 |
| A bonus with a payout date in this period | Step 3 — Bonus |
| A raise effective in this period | Step 3 — Salary Revision |
| Overtime from the employee's OT policy | Step 3 — Overtime |
| Shift allowance from the shift policy | Step 3 — Shift Allowance |
| A claim on a reimbursable salary component | Step 4 — Component Claim |
| An expense bill or advance request | Step 4 — Expenses |
| A deduction raised against an asset, loan or advance | Step 4 — Adhoc Deduction |
| A back-dated revision, or a payout held earlier | Step 5 — Arrears |
| Statutory figures from the company's configuration | Step 6 |

**L50 — Acting inside the run is the same action, not a copy.**
Approving a leave in step 1 **is** the leave module's approval — one
record, one audit entry, one notification. Approving a claim in step 4
is the claims approval. If HR approves it in either place the other
reflects it immediately. We never keep two versions of the same fact.

**L51 — And it writes back.** Whatever is decided in the run updates
the source: a voided bonus is marked voided on the bonus record; a held
bonus stays pending and reappears next period; a carried-forward
remainder becomes a pending amount visible wherever that bonus lives.
The run is not a dead end.

**L52 — Carry forward is a first-class state, in both directions.**
The webinar shows it on a bonus: a 50,000 bonus where HR pays part now
— an amount or a percentage — and the remainder is either **carried
forward** to a later period or **voided**.

**The same shape must exist for a deduction, where it matters more.**
A 50,000 recovery for a damaged asset cannot come out of one month's
salary. (To be clear: the webinar shows partial settlement on bonuses
only. Extending it to deductions is Neha's call, taken here because
without it the deduction screen is unusable for any real amount.)

**L53 — The deduction recovery schedule.** On an ad-hoc deduction:

| Field | Behaviour |
|---|---|
| Total amount | what is owed in full |
| Deduct this period | a value **or** a percentage |
| Remainder | **carry forward** to later periods, or **waive** |
| Instalments | optional — split evenly across N periods |
| Recovered to date | computed, read-only |
| Outstanding | computed, read-only |

Each period the outstanding balance appears by itself in step 4 until
it reaches zero, exactly as a pending bonus does. The payslip shows it
as a recovery line **with the remaining balance**, so the employee can
see the end of it.

**L54 — A floor protects the employee.** Net pay may not fall below a
configured minimum. If a recovery would breach it, the system reduces
this period's instalment, carries the rest forward automatically, and
says so on the row. We never silently take someone's whole salary.

**L55 — A deduction carries its origin.** The asset, loan or advance it
came from travels with it, so the employee sees why and HR can trace
it without asking anyone.

**L56 — Drag and drop: the honest answer.** There is **none** in the
payroll webinar or in any of the eighteen screenshots — I looked
specifically. The drag and drop Neha remembers is in the **Zoho
Projects** material: Kanban cards between columns, Gantt bars to
reschedule, reassigning a task by dragging it onto a less-loaded
person, and dragging fields into a form layout. Those belong in the
Projects spec, and the dashboard widgets already have it.

In payroll it earns its place in three spots and nowhere else:

1. reordering components on the **payslip template** (L32)
2. reordering **saved view columns** on any grid
3. reordering **cards on the payroll dashboard** (L22)

Everywhere else in payroll, dragging is slower than what L11–L13
already give HR: select-all-with-filter, inline grid edit, and import.
Dragging 200 rows is not speed.

---

## PART C — THE HR AND ADMIN PAYROLL AREA

**L21 — Payroll is a top-level area with its own tab row**, not a
single page. The tabs, left to right:

| Tab | What it is |
|---|---|
| **Dashboard** | company-wide payroll health — L22 |
| **Pay run** | the six-step run — `PAYRUN_SPEC.md` |
| **Payroll admin** | the operations pages — L30 |
| **Claims** | component claims and expenses across the company |
| **Loans & advances** | company-wide, if enabled |
| **Reports** | L33 |
| **Statutory filings** | country-driven; India shows its forms, others theirs |

Each tab respects the permission matrix; a tab the user cannot see is
absent, not greyed.

### L22 — The payroll dashboard (company-wide)

This is the screen Neha asked for and EMS does not have. It answers
"where does the company stand on payroll" in one look. Scoped by **pay
group**, and filterable by **business unit, department and location** —
every number on the page respects the filter.

**Band 1 — This period.** The current pay period, its dates, its state,
and how far through the six steps it is, with a link straight into the
run. Beside it: employees in the run, payroll processed `x / y`, and
the Total Payroll Cost equation from P15.

**Band 2 — What is waiting on you.** A row of counts, each a link
(L16):

- salaries that cannot process
- claims awaiting approval
- expense bills awaiting approval
- F&F settlements due this period
- employees on hold
- declarations awaiting proof verification
- overrides entered this period (so they can be reviewed before
  finalizing)

**Band 3 — Cost over time.** Total payroll cost by month for the last
twelve periods, as a line. Overlay headcount so cost per head is
readable. This is the single most useful chart an HR head has.

**Band 4 — Where the money goes.** For the selected period:

- cost split by **department**, by **location**, by **business unit** —
  one chart, with the dimension switchable
- the earnings-versus-deductions-versus-contributions split
- the statutory contribution breakdown, **driven by the country's
  configured components** (P11), never a fixed list

**Band 5 — Movement.** Biggest month-on-month changes, employee by
employee, with the reason — the same reason text as P42. New joiners
and leavers in the period. This is how HR catches a mistake before
finalizing rather than after.

**Band 6 — Statutory liabilities.** What is owed, to whom, by when, for
this period: each configured component with its amount, number of
employees and due date. Overdue in red.

**L23 — Every figure on the dashboard is computed by the backend** and
every chart is clickable through to the list of rows behind it.
Rule 13 applies to a dashboard exactly as it applies to a payslip.

**L24 — The dashboard is read-only.** It reports and routes; it does
not change anything. Actions happen on the screen the dashboard links
to. This keeps a high-traffic screen safe.

**L25 — Nothing on it is hardcoded to one country** — the contribution
blocks, the liability list and the filing deadlines all come from the
company's statutory configuration.

### L26–L32 — Payroll admin, the operations pages

**L26 — Salary structures.** Exists (`PayrollSetupPage`). Add: a
company-wide view of which structure each employee is on, and the count
per structure, with bulk reassignment.

**L27 — Employee salary and revisions.** Per-employee pay, history, and
the raises pipeline. Exists in part (`RaisesPage`, salary-history
endpoint).

**L28 — Statutory setup.** Components, rates and slabs for the
company's country, with effective-from dates and no hardcoding. Largely
exists.

**L29 — Pay groups.** New. A company may run more than one pay group —
different pay periods, different pay dates, different bank accounts.
The run and the dashboard are both scoped to one.

**L30 — Standing overrides and exclusions.** The place to see every
override and hold across the company, this period and historically,
with the comment and the actor. This is the audit screen HR needs when
someone asks why a figure differed. It is read-only; overrides are
entered inside the run.

**L31 — Company bank accounts.** The accounts payment batches draw
from. Numbers stored encrypted, shown by last four only.

**L32 — Payslip template.** Which components appear, how they are
grouped and named, the company logo, and whether a component is
itemised or rolled up.

**L33 — Reports.** Pay register, bank transfer statements, statutory
reports per component, cost by dimension, headcount and cost trend,
override log, and a year-to-date earnings report. Every one exports to
Excel and respects the same filters as the dashboard.

---

## PART D — THE PAY RUN

**L34 —** See `PAYRUN_SPEC.md`, items P1 to P54. The run is reached
from the Pay run tab and from Band 1 of the dashboard. Everything in
Part B of this file applies to it: the override contract (L5–L10)
governs steps 3, 5 and 6 and the LOP adjustment in step 1; the speed
rules (L11–L20) govern every list in every sub-step.

---

## PART E — THE EMPLOYEE'S PAYROLL

**L35 — The employee's payroll lives under My Space** and answers one
question: *what am I paid, and why?* It never shows a company figure or
another person.

**L36 — My payslips.** Exists (`MyPayslipPage`). The list by month,
each opening the payslip with download and print. A payslip appears
only once HR releases it (P53); before that the month is listed as
"not yet released", which is honest and stops the support ticket.

**L37 — My pay, explained.** New, and the highest-value thing we can
add for employees. For the current month: the earnings, the deductions,
the contributions, and **why this month differs from last month** —
the same compare data as P43, written for one person. An employee who
can see "two days loss of pay" never asks HR.

**L38 — My salary structure.** The annual package broken into its
components, with what each means. Read-only.

**L39 — My tax declarations.** Already flagged as a gap in the nav. The
employee declares their investments and exemptions against the
country's configured sections, uploads proof, and sees the status of
each — pending, verified, rejected with a reason. Shows the resulting
effect on take-home so the declaration is worth making.

**L40 — My claims.** Reimbursements and expenses: submit with a bill,
see the status, see which pay period it will be paid in. Exists in
part.

**L41 — My loans and advances.** If enabled: outstanding, instalment,
schedule, and which payslip each deduction appears on.

**L42 — My annual statements.** Year-to-date earnings, the annual tax
statement, and the salary certificate. Largely exists.

**L43 — My bank account.** The employee maintains their own. A change
goes through verification before it is used for payment, and never
alters a payment line already written for a finalized run.

**L44 — Nothing on these pages is overridable by the employee.** The
override contract is HR's. The employee's inputs are declarations and
claims, which are **requests** and follow an approval path.

---

## PART F — WHO SEES WHAT

**L45 —** Payroll permissions, per the `PermissionLevel` × `Scope`
matrix:

| Capability | own | team | org |
|---|---|---|---|
| `payroll.payslips` view | own payslips | — | anyone's payslip |
| `payroll.reimbursements` | own claims | approve team claims | all claims |
| `payroll.raises` | — | propose for team | all raises |
| `payroll.runs` view | — | — | see the run read-only |
| `payroll.runs` operate | — | — | run steps, preview, **finalize** |
| `payroll.runs` configure | — | — | pay groups, statutory setup |
| `payroll.structures` | — | — | create and assign structures |
| `payroll.dashboard` view | — | — | the company-wide dashboard |

**L46 — Two HR users may differ.** This is Neha's stated requirement:
one HR runs payroll, another configures it. `operate` versus
`configure` on `payroll.runs` is exactly that split, and it must work —
an `operate` user sees the run and the Finalize button but no control
that changes structures, rates or pay groups.

**L47 — `view` means the controls are absent.** Not disabled. A
read-only run shows the six cards, their state and the figures, with no
Save & Continue, no Preview, no Finalize.

---

## PART G — WHAT EXISTS, WHAT IS MISSING

**Exists.** The nav already carries My Space / Team / Organization
scopes for payroll. Backend: runs, readiness, the validation log,
payments, adjustments, holds, statutory overrides, overtime, raises,
reimbursements, tax worksheet, annual earnings, salary certificate.
Frontend: `PayrollRunPage`, `PayrollSetupPage`, `PayrollInputsPage`,
`PayrollDocumentsPage`, `MyPayslipPage`, `FnFPage`, `RaisesPage`,
`ReimbursementsPage`.

**Missing, in the order I would build it:**

1. **The payroll dashboard** (L22) — does not exist in any form
2. **The six-step run shell and gate** — `PAYRUN_SPEC.md` Part F
3. **The override contract as one shared component** (L5)
4. **The shared import wizard** (P9) and grid inline editing (L12)
5. **My pay, explained** (L37) — the employee-side compare
6. **My tax declarations** (L39) — already a known nav gap
7. **Pay groups** (L29)
8. **Standing overrides and exclusions** audit screen (L30)
9. **Payslip template** configuration (L32)
10. **Loans and advances** (L41) — only if Neha wants it now

---

## PART H — OPEN QUESTIONS AND PARKED IDEAS

**Parked — the accountant role.** Neha raised it and then set it aside:
a company accountant who may be let into the pay run by HR, to run
payroll on HR's behalf. The permission matrix already supports this
without a new role — grant `payroll.runs` at `operate` scope `org` to
whoever the company designates, and the matrix does the rest. Nothing
to build now. Noting it so it is not lost.

**Still open:**

- **Q1** — can a finalized period be reopened, and by whom? Default:
  no, corrections go forward as arrears.
- **Q2** — drag and drop: dashboard widgets, or somewhere in payroll?
- **Q3** — SMS and WhatsApp payslip delivery needs a provider. Build
  the controls behind a "not configured" state, or leave them out?
- **Q4** — loans and advances (L41): in scope now, or later?
- **Q5** — the performance 8-step cycle still needs screenshots.

---

## NEXT

With Q1–Q3 answered, `CC_PROMPT_08_PAYRUN.md` covers the run and
`CC_PROMPT_09_PAYROLL_HOME.md` covers the dashboard and the employee
pages. Both carry the standing rules S1–S10.
