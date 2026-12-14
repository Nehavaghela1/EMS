# work_prompt_10 — The payroll config tests verify nothing

The suite is green. `tests/integration/test_config_effects_payroll.py`
is the reason that green cannot be trusted for configuration.

`work_prompt_3.md` said, twice and in bold: **never assert on the
stored value, assert on the thing the setting is supposed to
control.** All but one of these tests assert the stored value.

## Exhibit 1 — writing a value and reading it back

```python
def test_payroll_working_days_basis_changes_setting_and_isolates_tenant(...):
    assert SettingsService(db).snapshot(...).payroll_working_days_basis.value == "calendar_days"
    _set_setting(db, owner_a, "payroll.working_days_basis", "working_days")
    assert SettingsService(db).snapshot(...).payroll_working_days_basis.value == "working_days"
```

That is the whole test. No salary, no LOP days, no divisor, no
money. If `working_days_basis` were ignored by every line of
payroll code, this test would still pass.

## Exhibit 2 — a test that tests itself

```python
def _round_to_step(amount, step):
    return (amount / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step

def test_payroll_raise_round_to_rounds_half_up(...):
    assert _round_to_step(Decimal("1055.00"), step_a) == Decimal("1060.00")
```

The test defines the rounding itself and then asserts its own
function's output. The raise service is never called. This proves
`_round_to_step` works. Nobody ships `_round_to_step`.

## Exhibit 3 — eight gates, no pay run

`test_payroll_gate_toggle_and_isolation` is parametrised over all
eight `payroll.gate_*` keys. Its body sets the value and reads it
back. It never starts or advances a pay run.

A gate that never fires passes this test. A payroll gate that
silently never fires is worse than no gate, because the screen
tells the user the run was checked.

## What to replace them with

Four tests for eleven keys is not coverage. Rewrite the file.

Every test calls the real service and asserts the real outcome:

1. assert the DEFAULT outcome, no override row
2. write the override
3. perform the action through the service layer
4. assert the OUTCOME changed
5. assert company B, no override, still gets the default

`test_locale_timezone_changes_punch_local_date` in
`test_config_effects_attendance.py` is the standard. It punches at
20:00 UTC, asserts Asia/Kolkata rolls it to the next day,
overrides to UTC, asserts it does not, and checks company B still
rolls. Match that.

### working_days_basis
Same salary, same LOP days, run the deduction through the payroll
service under each basis. Assert two different money figures.
`Decimal`, explicit `ROUND_HALF_UP`, never float.

### raise_round_to
Run a real raise through the raise service. Assert the amount it
produced. Delete `_round_to_step` — if the test needs its own copy
of the logic, the test is not testing the product.

### lop_correction_months
Keep if it already exercises the service. If it only reads the
setting, rewrite it too.

### the eight gates
Each gate gets two tests, both required:

- **blocks**: gate ON, its condition present in the data, starting
  or advancing a pay run is refused and the error names that gate.
  A refused run leaves no partial state.
- **lets through**: gate OFF, identical data, the run proceeds.

Build the blocking condition through the service layer — a real
pending leave, a real unresolved attendance row — never by setting
the gate's own flag.

## The finding that matters more than the tests

If a gate cannot be made to block with its own condition present,
do not write a test around what you find. Report it as:

```
<gate key> : GATE DOES NOT FIRE
             condition created: <what you created>
             pay run result: <what happened>
```

That sentence is worth more than eight green tests. Expect at
least one.

## Also outstanding

Eight `utcnow().date()` call sites in
`app/modules/time_leave/service.py` were listed and left alone:
lines 948, 1390, 1743, 1927, 2426, 2433, 2521, 3579.

`check_in` and `check_out` had a real bug there. For each of the
eight, say in one line whether it turns an instant into a
company-facing date. If it does, it has the same bug. Do not fix
them in this package — list them.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line pasted verbatim.

## Report

- one line per key: `PROVEN (what outcome changed)` /
  `GATE DOES NOT FIRE` / `WIRED TO NOTHING`
- the eight timezone call sites
- the full diff

A green run where a setting was never exercised is not a pass.
Say which keys you could not genuinely prove.

Do not push. Stop and wait.
