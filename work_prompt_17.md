# work_prompt_17 — Timezone fixes, batch 3: the rest

Do `work_prompt_16.md` first. This is the last batch.

Use `company_today(db, company_id, now=None)`. Line numbers will
have moved; find the sites by what they do.

## The 17 sites

```
app/modules/platform/service.py:343    dashboard today
app/modules/platform/service.py:1152   document/verification today
app/modules/platform/service.py:1195   verified_on date
app/modules/platform/service.py:1330   verified_on update
app/modules/platform/service.py:1397   platform today
app/modules/performance/service.py:902   cycle now_date
app/modules/performance/service.py:1035  cycle now_date
app/modules/performance/service.py:1895  performance today
app/modules/projects/service.py:491    project/task today
app/modules/projects/service.py:727    effective_from default
app/modules/projects/service.py:1549   project today
app/modules/projects/service.py:1735   project today
app/modules/identity/service.py:1131   default hire_date
app/modules/identity/service.py:1512   default hire_date on onboarding
app/workers/tasks/hr.py:268   scheduled HR job date
app/workers/tasks/hr.py:314   scheduled HR job date
app/scripts/sync_hr_employees.py:54   default hire_date on backfill
```

## Three that need thought, not just a swap

- **The two `workers/tasks/hr.py` sites.** A background job has
  no request and may process several companies in one pass. It
  cannot resolve one timezone up front. Resolve per company
  inside the loop, cached, and say how you did it.

- **`scripts/sync_hr_employees.py:54`.** A script may run with no
  company context at all. If it genuinely cannot know the
  company, say so and leave it, rather than inventing a default.

- **The two `identity/service.py` hire-date defaults.** A new
  employee created at 1am IST would be recorded as hired the day
  before. Small, but it shows on their record forever and feeds
  probation and notice periods.

## Platform sites

`platform/service.py` is partly super-admin surface spanning
companies. Where a date is genuinely platform-wide rather than
one company's, UTC is correct and it should stay. Say which of
the five fall that way rather than converting all of them.

## Tests

One test per site that is actually converted, asserting the date
moves with `locale.timezone`.

For any site you decide to leave on UTC, no test — but a line in
the report saying why.

## Then, the final count

After this batch, run:

```
grep -rn "utcnow()\.date()\|now(UTC)\.date()\|datetime\.now()\.date()" app/ --include=*.py | wc -l
```

Report the number and what each remaining one is. The number
should be small and every survivor should be a deliberate UTC
decision, not an oversight.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line verbatim.

## Report

- one line per site: fixed with its test, or left on UTC with the
  reason
- how you handled the worker and the script
- the final grep count and what survives
- the full diff

Do not push. Stop and wait.
