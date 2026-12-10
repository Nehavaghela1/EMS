# Phase 7 — attendance and leave policies

One branch (`phase/7-policies`), one PR, one commit per package. Stacked on `phase/6-hr`.

## 7.1 Attendance policy
- **Built:** named rule sets attached to a group, or to everyone. An employee gets the first policy by priority whose group they are in.
- **Rules:**
  - **Late arrival:** after the assigned shift's start plus a grace, in the company time zone.
  - **Short hours:** a present day under the full-day hours.
  - **Missed punch.**
  - Each rule has a count and a penalty of 0, 0.5 or 1 day.
- **Monthly settlement:** turns the marks into penalties per employee and rule. A penalty comes out of a chosen leave type first; whatever the balance can't cover is loss of pay. Settling again gives the leave back first, and settling is refused once the month's payroll is paid.
- **New tables:** `attendance_policies` and `attendance_penalties`. Spec 10.2i.
- **Decided:** a day with no attendance at all is already loss of pay in payroll (5.4), so it is not penalised a second time.
- **Phase 8:** wires the settled `lop_days` into the payroll run, together with the run gate that requires the month to be settled. Until then, settlement records penalties and takes leave, but payroll does not read them.
- **Tests:** `test_7_1_attendance_policies.py` (P1 to P5, including 429) and an isolation test.

## 7.2 Work calendar
- **Built:** days off per employee are decided in order: the shift's own weekly offs, then the location's work calendar, then the company weekend (as before). A location calendar holds weekend days, which Saturdays of the month are off, and half-day weekdays (0.5 in a leave).
- **Where it applies:** leave counting and approval, on-leave attendance rows, the regularization weekly-off check, the monthly calendar, and payroll's working days.
- **New:** table `work_calendars` and the column `shifts.weekend_days`. Spec 10.2j.
- **Holidays** stay company-wide or per department, as before.
- **Proof of no change by default:** with no calendar, every existing time/leave and payroll test passed unchanged (1200 passed).
- **Tests:** `test_7_2_work_calendar.py` and an isolation test.

## 7.3 Leave policy
- **Built:** per leave type:
  - accrual (yearly or monthly);
  - year-end action: carry forward with a cap (as before), carry forward everything, lapse, or encash, recorded on the closing year for payroll to pay;
  - expiry of carried days;
  - a negative-balance allowance;
  - the sandwich rule;
  - keeping the type for one group.
  The defaults reproduce the behaviour before.
- **Leave year change (SETTLED):**
  - It replaces the 2.3 lock. Each leave now stores the year it is charged to (`leaves.balance_year`, backfilled), so a change never moves a leave between years.
  - A preview says what happens. Either the current year runs on to the new start month, or it closes now, listing each balance's carried, lapsed and encashed days. A change that would go back into a closed year is refused, with the date it becomes possible.
- **Tests:** `test_7_3_leave_policy.py` (L1 to L7) and `test_7_3_leave_year_change.py` (Y1 to Y5; "today" is fixed by patching the clock).

## Shift extras (in the plan's phase 7)
- **Built:**
  - **Shift margin:** payable hours are those inside the shift widened by minutes before and after.
  - **Automatic check-out:** an hourly task (minute 40) closes a check-in left open past the shift's automatic check-out time, at the shift end, with a system punch and a note.
  - **Department assignment:** assign a shift to a whole department; anyone who already has a shift is skipped and listed.
  None of these changes anything by default.
- **Tests:** `test_7_5_shift_extras.py`. The automatic check-out test runs the real Celery task.

## 7.4 Screen: Policies
- **Built:** one screen with three tabs.
  - **Attendance:** policies and month settlement.
  - **Calendar:** location calendars.
  - **Leave:** each type's policy, and changing the leave year after a preview.
- **Tests:** `PoliciesPage.test.tsx` (4 tests).

## Also fixed
- **`reportlab` was missing from `pyproject.toml`.** It was already used for payslip PDFs, and the phase 6 letter tests were the first to render a PDF in CI. #124 has the fix, and it is cherry-picked here.
- **`ManagerDashboardFeatures.test.tsx` used the UTC date for "today".** The screen uses the local date, so the test failed between 00:00 and 05:30 IST. It never showed in CI, which only builds the frontend.

## Deliberate breaks
Two or three per package, each caught by the tests and then reverted. `grep -rn MUTATION app tests` is empty.

## Honest notes
- **The automatic check-out task** reads which companies have open check-ins as platform admin, then writes one company at a time, bound as that tenant. The older `attendance_punch` RLS policy cannot take the platform-wide binding (the empty-string cast fixed for other tables in phase 2), so per-company binding is also the safer design.
- **Encashed leave days** are recorded on the closing year. Paying them is part of the phase 8 payroll read-through.
- **Expiry of carried days** is counted when a leave is checked: carried days past their expiry count only as far as they were already used. No job removes them.

Open for Neha: none.
