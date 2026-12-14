# work_prompt_9 — Clear the cache, then fix the one real bug

The failure picture is much smaller than earlier files claimed.
Most of what we were chasing was stale cache. See
`work_prompt_8.md` for what went wrong.

Your last full run reported:

```
3 failed, 2949 passed, 3 skipped, 11043 warnings in 988.90s
```

That is the number to work from.

## 1. Clear the stale cache first

`.pytest_cache/v/cache/lastfailed` holds 19 entries, 14 of which
are node ids that no longer exist — renamed tests and one deleted
file (`tests/rules/test_2_2_employees.py`). They have been
poisoning every reading of this repository's health, mine
included.

Delete the pytest cache, run the full suite once under
`TZ=UTC venv/bin/pytest -q -rs`, and report the summary line
verbatim plus the fresh `lastfailed` contents. After a clean run
those two must agree.

## 2. Fix the one real bug

`tests/integration/test_config_effects_attendance.py::test_locale_timezone_changes_punch_local_date`

You found it: `AttendanceService.check_in()` at
`app/modules/time_leave/service.py:491` uses `utcnow().date()`
instead of the company's `locale.timezone`.

This is a genuine defect and it matters beyond one test. A punch
near midnight is recorded against the wrong calendar day, which
feeds attendance, then payroll.

Fix it so the punch date is derived in the company's configured
timezone. Then check whether `check_out()` and any other place
that turns an instant into a date has the same problem. Report
every location you find, fixed or not.

Do not change the test to match the code.

## 3. Fix the broken test

`test_leave_year_start_month_changes_leave_year_and_balance`
fails with `AttributeError` because the `Leave` model has no
`.leave_year` attribute.

The test was written against an attribute that does not exist.
Work out how leave year is actually determined in the service,
and rewrite the test to assert that behaviour — a leave on a
fixed date falling in one leave year under one setting and the
adjacent year under another, with the balance following it.

If leave year turns out not to be honoured at all, say so and
mark the test skipped with that reason rather than writing a test
that passes vacuously.

## 4. Settle the require_role test

`tests/security/test_permission_matrix_gaps.py::test_require_role_appears_in_no_router_file`
fails because `work_prompt_6.md` reverted the three statutory
reads to `require_role`, which was the right call.

The test asserts something that is not currently true and is not
currently intended. Either delete it, or rewrite it to allow
exactly those three routes as named exceptions with a comment
saying they are pending their own package.

Prefer the named-exception version. A silent deletion loses the
fact that they are still outstanding.

## 5. The two venvs

Confirm nothing references `.venv` — check `scripts/`,
`.github/workflows/`, `Makefile`, and any editor config. Report
what you find. Do not delete it.

## Reporting

Paste summary lines verbatim. If the summary count and the
`lastfailed` count disagree after a cache clear, say so and show
both rather than explaining one away.

## Report

- the clean run's summary line and fresh lastfailed
- every place an instant becomes a date without the company
  timezone
- what you did with the leave year test and why
- what references `.venv`

Do not push. Stop and wait.
