# Phase 8 — the payroll run gate

One branch (`phase/8-payroll-gate`), one PR, one commit per package. Stacked on `phase/7-policies`.

**The money rule held throughout:** nothing here recalculates an approved or paid run, an issued payslip, or past arrears. Every change affects runs made from now on. Items already made keep what they were made with; tests show this for overrides (O3) and holds.

## The payroll read-through (done first, as the plan asked)

Before phase 8, a run checked only four things:
1. the month is complete;
2. the country's payroll rules are ready;
3. there is no second regular run for the month;
4. the statutory rate rows exist.

Everything else was used silently or missing. The six steps from the plan, as found:

| Step | Before phase 8 | Now |
|---|---|---|
| 1. Leave, attendance and loss of pay settled | Loss of pay came from attendance and approved leave. A **pending** leave, a pending correction or a missed punch quietly counted as no loss of pay. Attendance penalties (7.1) were never read. Nothing checked that the month was settled. | The run gate (8.1) blocks on pending leaves, pending corrections, and an unsettled attendance month. Penalty loss of pay is charged (8.2). |
| 2. Joiners, exits and F&F | Joiners and leavers were prorated, but **people who left during the month were silently dropped from the run**: they were already inactive. Nothing checked F&F. | Leavers are paid their final month (8.2). If a settled F&F already paid it, they are skipped (`paid_in_fnf`), and F&F leaves the salary to a run awaiting approval. The gate warns about exits without F&F. |
| 3. Bonus, salary revision, overtime | Mid-month revisions were split by calendar days, and back-dating into a paid month was refused. There was **no bonus or one-off earning**. Project overtime amounts were never paid to salaried staff. | One-off earnings (bonus, arrears, other) come in 8.3. Overtime: see "Not done". |
| 4. Reimbursements, one-off payments and deductions | Reimbursements were included and locked to the run. There was **no one-off deduction**. | One-off deductions (recovery, other) come in 8.3. The gate warns about pending claims. |
| 5. Holds and arrears | **No hold. No arrears.** | Salary holds come in 8.4. Arrears are entered as an `arrears` line (8.3). |
| 6. Statutory overrides per employee | Company-level only. The tax regime was always the company's. | Per-employee PF, ESI, professional tax and tax regime come in 8.5. |

Also found: **year-end encashed leave (7.3) was never paid.** The run now pays it (8.3).

## 8.1 The run gate
- **Built:** `GET /payroll/runs/readiness` lists seven checks, each with a count and up to 20 people. A run is refused (409) while a blocking check finds something.
- **Severity per check** is a company setting (block, warn or off), shown on Company & Locale:
  - **block** by default: pending leaves, pending corrections, unsettled attendance (only with policies);
  - **warn** by default: unresolved attendance days, pending reimbursements, exits without F&F, missing salary.
- **Settlement record:** settling a month now writes `attendance_settlements`.
- **Existing tests:** every payroll suite passed unchanged with these defaults.

## 8.2 Leavers, F&F guard, penalty loss of pay
See the table above. Tests: `test_8_2_leavers_and_penalties.py`. F&F now also counts a run that is processing or awaiting approval as paying the month.

## 8.3 One-off pay and encashment
- **`payroll_adjustments`:** earnings (bonus, arrears, other) and deductions (recovery, other) per employee and month. They are taken into the month's next run, and given back if that run is deleted.
- **Engine treatment:**
  - one-off earnings join the gross after PF, ESI and professional tax;
  - a taxable one enters the tax projection once;
  - deductions come off last;
  - a run with negative net pay is refused.
  The tax figures are hand-worked in `tests/unit/test_payslip_engine_one_off.py`.
- **Encashed leave** is paid at a full month's basic / 30 per day (the F&F convention), and counted as paid when the run is approved.

## 8.4 Salary holds
A hold placed before the run, or after approval, leaves the item out of the payment file and makes it impossible to mark paid until it is released. A paid salary cannot be held.

## 8.5 Statutory overrides per employee
PF, ESI and professional tax on or off for one employee, and their own tax regime (that regime's slabs are loaded, and the run is 409 if none are in force).

## 8.6 Screens
Payroll inputs (`/payroll/inputs`) has four tabs: Readiness, One-off pay, Holds, Statutory overrides. The run-check severities are on Company & Locale.

## Tests and deliberate breaks
- Tests per package are in `tests/rules/test_8_*.py`, `tests/unit/test_payslip_engine_one_off.py`, isolation tests for every new table, and `PayrollInputsPage.test.tsx`.
- Every package had two to four deliberate breaks, each caught and reverted.

## Answered by Neha (ws_phase8_answers.md) and built

**The principle behind both answers:** the system always computes a default, the run gate always shows it, and HR can always overwrite it.

### 8.7 Corrections after a paid month
- **What it does:** a run recalculates loss of pay for the paid regular runs of the last N months (setting `payroll.lop_correction_months`, default 3; 0 is off). It uses the same calculation as a run; that calculation is now one shared helper. The paid month itself is never recalculated.
- **The resulting line:** a difference becomes an arrears line (fewer loss-of-pay days now) or a recovery line (more). The amount is days × the day's pay as that month paid it: salary earnings paid, one-off lines excluded, divided by days paid.
- **Where HR sees it:** in the run gate (check `auto_lines`). The lines are also made before every run, so nothing is silent.
- **What HR can do:** overwrite the amount, which is then kept, or dismiss the line, which is never made again.
- **Not counted twice:** a correction taken into a run is never repeated.
- **Tests:** `test_8_7_lop_corrections.py` (K1 to K5). Three deliberate breaks were caught.

### 8.8 Overtime policies
- **What a policy is:** a named policy with a multiplier (1.0, 1.5 or 2.0), a wage base (basic, basic + DA, basic + DA + retaining, or gross) and a group, assigned through groups only.
- **Which one applies:** the active policy with the lowest priority whose group the employee is in, else the company default, else none. Never a sum of two.
- **Built-in default:** while a company has no policy at all, 2.0 × basic + DA for hourly staff. It is flagged **unverified**, and both figures must be confirmed against the bare Act before they compute real pay.
- **Calculation:** wage base / working days / full-day hours × multiplier × the month's approved overtime hours (time entries marked overtime). DA is the salary component coded `DA`, and the retaining allowance is coded `RA`.
- **The resulting line:** an automatic overtime line, shown in the run gate, where HR can overwrite or dismiss it.
- **Tests:** `test_8_8_overtime.py` (V1 to V4). Four deliberate breaks were caught.

### 8.9 Screens
- `/settings/overtime` lists the policies. The editor has a live list of who a policy covers, and a company-default option that disables the group picker.
- The Readiness tab works out the month's corrections and overtime, where HR changes an amount or dismisses a line.

## Still not done, with the reason
- **A different professional-tax state per employee.** Overrides cover on or off only; the company's state applies.
- **One-off earnings and ESI or bonus law.** They are kept out of PF, ESI and PT wages. Whether a particular payment counts as "wages" for ESI is a legal question per payment type, to be confirmed before it computes real pay.
- **Overtime and corrections are not part of PF, ESI or PT wages** (they are one-off lines). The same legal check applies.

Open for Neha: none.
