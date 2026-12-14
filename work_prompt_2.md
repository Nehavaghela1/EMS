> **Do `work_prompt_4.md` first.** 18 backend tests are failing and
> must be classified before any new work starts.

# work_prompt_2 — Configuration effect tests, batch 1 gap

File: `tests/integration/test_config_effects_attendance.py` (exists)

## What is already there

Six tests, covering:

- `locale.timezone` — proven
- `locale.date_format` — skipped, no formatter exists. Correct.
- `locale.name_display` — skipped, no formatter exists. Correct.
- `attendance.weekend_days` — proven
- `attendance.half_day_hours_threshold` — proven
- `leave.year_start_month` — proven

## What is missing

Three keys from the batch were dropped without a test and without
a skip:

```
attendance.full_day_hours
attendance.pay_mode
attendance.worked_hours_basis
```

A key that is neither tested nor explicitly skipped looks covered
when it is not. Add them to the same file, in the same style as the
tests already there.

## The shape every test takes

1. assert the DEFAULT behaviour, with no override row present
2. write an override for the key
3. perform the real action through the service layer
4. assert the OUTCOME changed to match the override
5. assert company B, with no override, still gets the default
   from the same code path

Never assert on the stored value. Assert on the thing the setting
controls.

## What each of the three must prove

- **attendance.full_day_hours** — hours just under the threshold
  are not a full day, hours at or over it are. Change the threshold
  and the same worked hours reclassify. Test the boundary value
  exactly, not only values either side of it. The half-day test
  already in this file is the pattern to follow.
- **attendance.pay_mode** — the attendance figure that reaches
  payroll changes with the setting, for identical punch data.
  Assert the figure payroll receives, not the mode.
- **attendance.worked_hours_basis** — the same, for the basis on
  which worked hours are computed.

## Rules

- Money is `Decimal` with explicit `ROUND_HALF_UP`. Never float.
- `company_id` comes from the verified JWT only.
- Go through the service layer. Do not call repositories directly
  and do not hand-write the setting lookup inside the test.
- Reuse the fixtures already in this file. Do not build new ones
  alongside them.
- Explicit dates. Never `date.today()`.
- Each test names its key in the docstring.

## If a key is wired to nothing

If one of these three is read nowhere in `app/`, do not write a
test that passes anyway, and do not drop it. Mark it
`@pytest.mark.skip` with the reason stated as **configurable but
wired to nothing**, the way the two locale keys were handled, and
report it by name.

## Gate

Run the full backend test suite ONCE at the end, under `TZ=UTC`.
If a step fails earlier, re-run only the affected test files, never
the whole suite.

## Report

- one line per key: `PROVEN` / `SKIPPED (reason)` /
  `WIRED TO NOTHING`
- the full diff
- confirm all nine keys of batch 1 are now either proven or
  explicitly skipped, with none unaccounted for

Do not push. Stop and wait.