# work_prompt_48 — The override engine does nothing; mutation testing never ran

Branch: `fix/48-overrides-and-gates`, from `main`.
Commit in 2 or 3 logical parts, push, open a PR.
Never merge, never push to main.

This is correctness, not looks. It is independent of 46 and 47 and
can run alongside them.

## 0. Read this first: you have been using the wrong virtualenv

The repository has two:

```
venv/    the working one — reportlab, python-docx, pillow, lxml, mutmut
.venv/   incomplete — missing all of the above
```

Every "missing dependency" in the last several packages came from
this. Three PDF tests were reported as failures and were not
failures. Mutation testing was reported as impossible — `"mutmut is
not installed in .venv, so mutation testing was not run"` — across
WP40 to WP45.

**`venv/bin/mutmut` exists.** It has been installed the whole time.
Six packages shipped with no mutation testing for a reason that was
never true.

From now on: **`venv`, never `.venv`.** Every command in this package
and every package after it. If a tool seems missing, check `venv`
before reporting it absent.

Put this in `CLAUDE.md` under the development-setup section, as a
rule, so the next session does not repeat it.

## 1. The override engine has one consumer

WP41 built per-employee, per-department, per-location, per-group
overrides. Five settings are marked `overridable=True`. HR can save
all five through the drawer, and the drawer confirms the save.

`value_for(` is called in **exactly one place** in the whole backend:

```
app/modules/time_leave/service.py:4192   attendance.full_day_hours
```

So four of the five settings are saved and then ignored, and the
fifth applies only during monthly settlement — not at punch, not in a
payroll run. An owner sets a different weekend for one department and
nothing anywhere behaves differently.

By Neha's standing rule, a package with a known gap this size is not
finished. Finish it.

### What to do

Find every place that reads one of the five overridable settings
through the company-wide `value(` and decide, per call site, whether
it is about a person:

- `attendance.weekend_days`
- `attendance.full_day_hours`
- `attendance.half_day_hours_threshold`
- `attendance.pay_mode`
- `attendance.worked_hours_basis`

A call site that computes something **for an employee** uses
`value_for(company_id, key, employee)`. A call site that is genuinely
company-wide — a settings screen showing the company default, say —
keeps `value(`. List every site and which you chose, with the reason.

The ones that certainly matter: marking a day present, half-day or
absent; the monthly attendance calendar; loss-of-pay; the payroll
run's attendance basis; the attendance export.

**Watch the N+1.** These resolve per employee, and a payroll run
loops over everyone. `SettingsService` does not cache — two queries
per call, as the WP21 work found. Resolve once per run or per request
and pass it down, or add a per-request cache. A correct answer that
makes a 500-employee run take minutes is not a fix.

### Tests

New `tests/rules/test_48_override_consumers.py`:

- O1 a department override for `weekend_days` changes which days are
  marked weekend for someone in that department, and does not change
  it for someone outside it.
- O2 an employee override beats a department override beats a
  location override beats the company value — the full priority
  chain, end to end through a real request, not through `value_for`
  in isolation (WP41 already tested the resolver; this tests that
  the product uses it).
- O3 `full_day_hours` overridden for one employment type changes
  present/half-day for those employees in the monthly calendar.
- O4 `pay_mode` and `worked_hours_basis` overrides reach the payroll
  run and change the amount — assert the figure, and pin India's
  unchanged default figures alongside it.
- O5 a payroll run for 50 employees with overrides in place does not
  issue a settings query per employee per setting. Assert a query
  count or a resolve count, so the N+1 cannot come back silently.

Break each one, confirm the right test goes red, restore, show
`grep -rn MUTATION app tests frontend/src` prints nothing.

## 2. Mutation testing, actually run

With `venv/bin/mutmut`, run it on the code this package touches and
on what WP40–45 shipped without it. Scope each run to one or two
files and to the tests that reach them — the WP28 lesson: a run
across whole service files took twenty minutes and had to be
rescoped twice.

Priority order, highest value first:

1. `app/modules/identity/service.py` — `value_for` and the priority
   chain. **If a mutant that reorders the priority survives, the
   chain is not really tested** and O2 above is not doing its job.
2. `app/core/payroll_packs.py` — `excluded`, `offers`,
   `switch_defaults`.
3. `app/modules/payroll/payslip_engine.py` — whatever WP33 changed.

For each run report: mutants, killed, survived, not-reached, wall
time, and a verdict per survivor. If a run looks like it will pass
30 minutes, stop and report rather than letting it run.

A survivor is not automatically a missing test. Say which it is:
harmless (error wording, a log label), already covered by a test
outside the selected set, or a real hole — and for a real hole,
write the test.

## 3. Add the gate so this cannot silently lapse

Add mutation testing to `scripts/package_gate.sh` as an opt-in step
with the scope and the test selection fixed, so a future package runs
it with one command and has no excuse.

## Gate

Under `TZ=UTC`, once at the end, using `venv`:

- `venv/bin/ruff check .` and `venv/bin/ruff format --check .`
- `venv/bin/mypy app`
- `venv/bin/alembic heads` — exactly one head
- the full backend suite, once
- frontend lint, build, vitest
- the no-hardcoding grep from `work_prompt_36.md`

Name every skipped test and why. No heredocs, no `python -c`.

## Report

- The list of call sites, with the choice made at each and why.
- The O5 query or resolve count, before and after.
- The mutation tables, per file, with a verdict per survivor.
- Confirmation that `CLAUDE.md` now carries the venv rule.
- Which of WP40–45 you were able to cover retroactively, and which
  still have no mutation coverage.
