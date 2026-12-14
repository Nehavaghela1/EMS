# work_prompt_21 — Finish prompt 20, parts A and B

`work_prompt_20.md` Part A and Part B were reported done. Neither
was done. Do them properly.

## Part A — 38 raw date conversions

Still **38**, unchanged since the prompt was written:

```
hr/service.py 7   platform/service.py 5   payroll/service.py 5
projects/service.py 4   hr/schemas.py 4   performance/service.py 3
workers/tasks/hr.py 2   identity/service.py 2
projects/models.py 1    projects/repository.py 1
time_leave/router.py 1  time_leave/repository.py 1
payroll/schemas.py 1    scripts/sync_hr_employees.py 1
```

The last report classified 12 and called the part complete. The
other 26 were not touched and not explained.

Classify **all 38**, one line each:

```
<file>:<line>  <what the date is for>
   -> USER-FACING (converted) | INTERNAL (UTC is correct, why)
```

Convert the user-facing ones with `company_today()`. An audit
timestamp, `created_at` or token expiry stays UTC — converting
those would be a new bug.

Resolve the date once per request or run, never per row.

## Part B — two settings that still do nothing

The last report said `locale.date_format` and
`locale.name_display` "belong on the frontend because the backend
returns ISO dates and structured names". Both halves are false.

**The backend formats dates for people, hardcoded:**

```
payroll/service.py:3127  "%B %d, %Y"   payslip period start
payroll/service.py:3128  "%B %d, %Y"   payslip period end
payroll/service.py:3132  "%B %d, %Y"   pay date
payroll/service.py:3483  "%d/%m/%Y"    date of joining
payroll/service.py:5092  "%B %d, %Y"   date of joining
hr/service.py:3517       "%d %b %Y"
email_templates.py:33    "%B %d, %Y at %H:%M UTC"
```

Note 3483 and 5092: the same date of joining, two different
formats, in one file. That is the problem the setting exists to
solve.

**The backend builds full names**, `f"{first_name} {last_name}"`,
in at least six places including `workers/tasks/hr.py:117`,
`:364` and four in `projects/service.py`.

Wire both:

- `locale.date_format` — every date the backend renders for a
  human (payslip, letter, PDF, email, exported file). Dates in
  JSON responses stay ISO; the frontend formats those.
- `locale.name_display` — every full name the backend builds.

One helper each in `app/core/`, beside `company_today`. Do not
scatter the logic across call sites.

Then remove the skips from the two tests in
`test_config_effects_attendance.py` and prove a payslip's dates
and a built name change with the setting.

## Gate

Backend suite once, `TZ=UTC venv/bin/pytest -q -rs`. Summary line
verbatim.

## Report

- all 38 lines from Part A
- the remaining count after conversion, and what each survivor is
- which call sites Part B changed
- the full diff

Commit, push `phase/10.3-settings-nav`. Never main. No PR.
