# work_prompt_15 — Timezone fixes, batch 1: money and validators

Do `work_prompt_14.md` first.

The classification is accepted with one correction below. 44 of
49 sites take a user-facing date from UTC. Fixing all 44 in one
change would be unreviewable, so this is batch 1 of 3: the sites
where being a day out costs money or blocks a user outright.

Use the existing `company_today(db, company_id, now=None)` helper
from `app/core/timezone.py`. Do not write a second one.

## One correction to the classification

`app/modules/hr/service.py:2870` was marked INTERNAL TIMESTAMP.
It reads:

```python
# Effective date validation for education and experience
today_utc = utcnow().date()
```

It validates user-entered effective dates against today. That is
user-facing, and the variable name is what makes it look
otherwise. Treat it as a bug and include it in this batch.

Re-check the other four you marked INTERNAL on the same basis —
is the date compared against something a user typed or sees? Say
whether each still stands.

## Batch 1 — these 14 sites

Payroll, where a wrong day changes money:
```
app/modules/payroll/service.py:256   salary structure in force
app/modules/payroll/service.py:445   current/future salaries
app/modules/payroll/service.py:724   salary in force
app/modules/payroll/service.py:933   statutory rate in force
app/modules/payroll/service.py:1592  payroll today
app/modules/payroll/service.py:3912  payroll today
app/modules/payroll/service.py:5028  salary in force
app/modules/payroll/schemas.py:391   future-date validator
```

Validators, where a wrong day rejects valid input:
```
app/modules/hr/schemas.py:884   future-date validator
app/modules/hr/schemas.py:920   future-date validator
app/modules/hr/schemas.py:982   future-date validator
app/modules/hr/schemas.py:1017  future-date validator
app/modules/hr/service.py:2870  education/experience effective date
app/modules/hr/service.py:2130  last_working_date fallback
```

The validators matter more than they look. At 2am in Asia/Kolkata
the UTC date is still yesterday, so a user entering today's date
is told "Date cannot be in the future" and cannot proceed.

## The problem the validators raise

A Pydantic validator has no database session and no company id,
so `company_today(db, company_id)` cannot be called from inside
one.

Decide how to handle that and say which you chose:

- move the check out of the schema into the service, where the
  company is known, or
- pass the company timezone into the validation context, or
- another approach you can justify

Do not leave the validators on UTC because the fix is awkward,
and do not guess a timezone inside the schema.

## Performance

Several of these sit in loops over employees or pay items. Resolve
the company's date **once per request or per run** and pass it
down. A settings lookup per row is not acceptable.

## Tests

Each fixed site needs a test that asserts the date moves with
`locale.timezone` — not a test that reads the setting.
`test_locale_timezone_changes_punch_local_date` is the pattern.

For the validators specifically: a date that is today in
Asia/Kolkata but tomorrow in UTC must be accepted.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line verbatim.

## Report

- one line per site: fixed, and the test that proves it
- your answer on the four remaining INTERNAL sites
- how you solved the validator problem, and why
- the full diff

Batches 2 and 3 come after. Do not start them.

Do not push. Stop and wait.
