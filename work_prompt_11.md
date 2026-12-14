# work_prompt_11 — Finish the three open items

Do `work_prompt_10.md` first if it is not done. This file is the
remaining work after it.

## 1. The timezone bug is wider than time_leave

`check_in` and `check_out` were fixed. They were two instances of
a pattern that appears **49 times** across `app/`:

```
app/modules/hr/service.py          11
app/modules/payroll/service.py      8
app/modules/platform/service.py     5
app/modules/time_leave/service.py   4   (lines 948, 1390, 1743, 1927,
                                         2426, 2433, 2521, 3579)
app/modules/projects/service.py     4
app/modules/hr/schemas.py           4
app/modules/performance/service.py  3
app/workers/tasks/hr.py             2
app/modules/identity/service.py     2
app/scripts/sync_hr_employees.py    1
app/modules/time_leave/router.py    1
app/modules/time_leave/repository.py 1
app/modules/projects/repository.py  1
app/modules/projects/models.py      1
app/modules/payroll/schemas.py      1
```

(the pattern: `utcnow().date()`, `now(UTC).date()`,
`datetime.now().date()`)

**Most of these are fine.** An audit timestamp, a `created_at`, a
token expiry — UTC is correct there and must stay UTC. Converting
those to local time would be a new bug.

The defect is only where an instant becomes **a calendar day a
user sees or a calculation uses**: an attendance date, a leave
date, a payroll period boundary, a probation or notice-period end,
a document validity date.

### What to do

Go through all 49. For each, one line:

```
<file>:<line>  <what the date is used for>
   -> USER-FACING DATE (bug, fix it)
   -> INTERNAL TIMESTAMP (correct as UTC, leave alone)
```

Then fix only the USER-FACING ones, using the same approach as
`check_in`: resolve the company's `locale.timezone` and convert
before taking `.date()`.

Two things to get right:

- **Do not call `SettingsService` once per row.** `check_in`
  handles one punch, so a lookup there is cheap. A loop over a
  thousand employees must resolve the timezone once and reuse it.
  Where the fix sits inside a loop or a bulk path, hoist it.
- A shared helper is better than 20 copies of the conversion. Put
  one in a sensible place and use it everywhere.

Every date you change needs a test proving it moves with the
setting. Not a test that reads the setting — a test that asserts
the date.

If a site is genuinely unclear, mark it `UNCLEAR` and leave it.
Guessing wrong in either direction creates a bug.

## 2. Prove leave.year_start_month

`test_leave_year_start_month_changes_leave_year_and_balance` is
skipped because `LeaveService.apply_leave` refused the March
request with `0 available, 1 requested`. That is a fixture
problem, not a product finding, and it leaves the key unproven.

Build the fixture properly: a `LeaveType` with enough accrued
balance, probation satisfied, so a leave in March is actually
allowed. Then prove the real thing:

- a leave on a fixed date falls in one leave year under one
  `leave.year_start_month`, and the adjacent year under another
- the balance follows it
- company B with no override still gets the default

Remove the skip. If, with a correct fixture, the leave year turns
out not to be honoured at all, that is a real finding — report it
as `WIRED TO NOTHING` and keep the skip with that reason instead.

## 3. Push the branch

Everything is committed on `phase/10.3-settings-nav`. Push that
branch and nothing else:

```
git push -u origin phase/10.3-settings-nav
```

Rules, strictly:

- **Never push to `main`.**
- **Do not open a pull request. Do not merge.** Neha does both.
- Push only after the full suite is green.
- If `git` reports a `.lock` file under `.git`, do not delete it.
  Rename it (`mv .git/index.lock .git/stale-index-lock`) and say
  you did.

Neha has asked for this explicitly, which is why it overrides the
standing rule that agents never push.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Paste the summary line verbatim. Push only if it is green.

## Report

- the 49-line classification from section 1, and which you fixed
- whether `leave.year_start_month` is proven or wired to nothing
- the summary line, and confirmation the branch was pushed
- the full diff

Stop and wait.
