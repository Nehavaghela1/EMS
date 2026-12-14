> **Do `work_prompt_4.md` first.** 18 backend tests are failing and
> must be classified before any new work starts.

# work_prompt_3 — Configuration effect tests, batch 2 of 3

New file: `tests/integration/test_config_effects_payroll.py`

Read `work_prompt_2.md` first. The same five-step shape, the same
rules, and the same reporting format apply here. Do not repeat
batch 1's tests.

## The eleven keys in this batch

```
payroll.working_days_basis
payroll.raise_round_to
payroll.lop_correction_months
payroll.gate_auto_lines
payroll.gate_pending_leaves
payroll.gate_pending_regularizations
payroll.gate_attendance_not_settled
payroll.gate_unresolved_attendance
payroll.gate_pending_reimbursements
payroll.gate_exits_without_fnf
payroll.gate_missing_salary
```

## What each test must actually prove

- **payroll.working_days_basis** — the per-day divisor changes, so
  the same salary and the same LOP days produce a different
  deduction. Assert the money figure, not the divisor.
- **payroll.raise_round_to** — set it to a value, run a real raise,
  assert the resulting amount is rounded to that step. Then set a
  different step and assert the same input rounds differently.
  Include a value that sits exactly halfway, and assert
  `ROUND_HALF_UP` behaviour explicitly.
- **payroll.lop_correction_months** — a correction inside the
  window is picked up as arrears; the same correction outside the
  window is not.

## The eight gates

Each of the eight `payroll.gate_*` keys gets the same pair of
tests, and both halves are required:

1. **The gate blocks.** With the gate ON and the condition it
   guards present in the data, starting or advancing a pay run is
   refused, and the error names that gate. A run that is refused
   must leave no partial state behind.
2. **The gate lets through.** With the gate OFF and the identical
   data, the same run proceeds.

A gate that cannot be made to block with its own condition present
is not a working gate. Report it as **gate does not fire** rather
than writing a test around the behaviour you find. This is the
single most important part of this package: a payroll gate that
silently never fires is worse than no gate, because the screen says
the run was checked.

Set up the blocking condition through the service layer — a real
pending leave, a real unresolved attendance row — not by poking the
gate's own flag.

## Rules

As in `work_prompt_2.md`. In particular: money is `Decimal` with
explicit `ROUND_HALF_UP`, services own the commit, and company B
with no override must still get the default from the same code
path.

## Gate

Run the full backend test suite ONCE at the end, under `TZ=UTC`.
If a step fails earlier, re-run only the affected test files, never
the whole suite.

## Report

- one line per key: `PROVEN` / `SKIPPED (reason)` /
  `WIRED TO NOTHING` / `GATE DOES NOT FIRE`
- every file changed, with the full diff
- names of any tests skipped and why

Do not push. Stop and wait.