# work_prompt_13 — Finish 11, then build 12 in two parts

## 1. Re-run and push

The full suite has not been run since the `_freeze_utc` fix. Run
it once:

```
TZ=UTC venv/bin/pytest -q -rs
```

If green, push the branch and nothing else:

```
git push -u origin phase/10.3-settings-nav
```

Never `main`. No pull request. No merge. If a `.lock` file
appears under `.git`, rename it rather than deleting it, and say
you did.

## 2. The 49 sites were not classified

`company_today()` is good, and using it in 12 places in
`time_leave/service.py` was more than you reported. Credit for
that.

But the count of `utcnow().date()` / `now(UTC).date()` /
`datetime.now().date()` across `app/` is **still 49**. Not one
was removed.

Your report said they are "internal timestamps, schema
validators, or left untouched for their own packages". Those are
three different things, and the third means not classified.

`work_prompt_11.md` asked for one line per site. Do that now. All
49:

```
app/modules/hr/service.py          11
app/modules/payroll/service.py      8
app/modules/platform/service.py     5
app/modules/time_leave/service.py   4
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

One line each:

```
<file>:<line>  <what the date is used for>
   -> USER-FACING DATE (bug) | INTERNAL TIMESTAMP (correct) | UNCLEAR
```

`hr/service.py` and `payroll/service.py` hold 19 of the 49
between them. Probation ends, notice periods, payroll period
boundaries — if any of those take their date from UTC, they carry
the same defect `check_in` had.

**Classify all 49 in this package. Fix none of them.** The list
is what I need. Fixes get their own package once we can see the
shape of it.

## 3. Then the gates, in two parts

You were right that `work_prompt_12.md` is a feature package. Do
it in two, not one.

### Part A — find out what is buildable

For each of the 8 gates, without writing the gate:

```
<gate key> : condition  -> DETECTABLE (how, which table/field)
                        -> CANNOT DETECT (what the model lacks)
```

Then say how many of the 8 would block a pay run on current seed
data if switched on at their `block` default.

Report that and stop. If several gates cannot be detected, the
package changes shape and Neha needs to know before you build.

### Part B — build them

Only after Part A is reported. One shared mechanism resolving all
eight settings once per run, collecting results, then deciding.
`block` refuses and names the gate, `warn` proceeds and records,
`off` skips. A refused run leaves no partial state.

Do not change any catalogue default to make the rollout quieter.

## 4. One note on the leave year test

`test_leave_year_start_month_changes_leave_year_and_balance`
proves `_leave_year()` returns the right year. Good enough to
call the key honoured.

It does not prove the second half of its own name — that a
balance follows the year boundary. Either prove that too, or
rename the test to say what it actually checks. A test whose name
overstates it is a trap for whoever reads the suite next.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line verbatim.

## Report

- the suite result, and whether the branch was pushed
- the 49-line classification
- the Part A table and the seed-data number
- what you did about the leave year test name

Stop and wait.
