# work_prompt_16 — Timezone fixes, batch 2: HR and leave

Do `work_prompt_15.md` first.

Batch 1 covered payroll and the validators. Batch 2 is the HR and
leave sites, where a wrong day changes what an employee is owed
or allowed to do.

Use `company_today(db, company_id, now=None)` from
`app/core/timezone.py`. Do not write another helper.

## The 14 sites

```
app/modules/hr/service.py:1081   career history effective date
app/modules/hr/service.py:1705   HR today
app/modules/hr/service.py:1778   HR today
app/modules/hr/service.py:1861   HR today
app/modules/hr/service.py:1999   HR today
app/modules/hr/service.py:2064   HR today
app/modules/hr/service.py:2610   HR today
app/modules/hr/service.py:3577   HR today
app/modules/hr/service.py:3630   letter.date
app/modules/time_leave/service.py:958   regularization max-age cutoff
app/modules/time_leave/service.py:1947  as_of_date default
app/modules/time_leave/service.py:2446  leave balance on_date default
app/modules/time_leave/service.py:2453  current_leave_year
app/modules/time_leave/router.py:597    default year query param
```

Line numbers will have moved after batch 1. Find them by what
they do, not by number, and say so if one has gone.

## Two that deserve a second look

- **`time_leave/service.py:958`, the regularization cutoff.** A
  user who may regularize attendance for N days gets a window
  that is a day short or a day long depending on the hour. Prove
  the boundary: the last allowed day must still be allowed, and
  the day before that must not be.

- **`hr/service.py:3630`, `letter.date`.** This is the date
  printed on a letter an employee receives. A letter dated a day
  earlier than it was issued is wrong on paper, and nobody will
  report it as a bug.

## Performance

Several of these sit in loops over employees. Resolve the date
once per request and pass it down. Never a settings lookup per
row.

## Tests

One test per site, asserting the date moves with
`locale.timezone`. Not a test that reads the setting.

The regularization cutoff gets a boundary test as described
above.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line verbatim.

## Report

- one line per site: fixed, and the test that proves it
- any site whose line has moved or that no longer exists
- the full diff

Do not push. Stop and wait.
