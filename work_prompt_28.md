# work_prompt_28 — Mutation testing on the configuration surface

Every settings test we have passes. That tells us the code runs.
It does not tell us the tests would notice if the code were
wrong.

Mutation testing answers that: change the code on purpose, in
small ways, and see whether a test fails. A mutation nothing
catches is a hole in the suite, whatever the coverage number says.

`scripts/package_gate.sh` already greps for leftover `MUTATION`
markers, so the idea exists in the repo. The tool does not.

## Scope

Do not mutate the whole codebase. It would run for hours and
drown the result. Mutate only where a wrong answer costs money or
access:

```
app/core/dependencies.py          the permission guard
app/core/permission_catalogue.py  level and scope resolution
app/core/settings_catalogue.py    default resolution
app/core/timezone.py              company_today
app/modules/payroll/service.py    PayrollReadinessService,
                                  the pay and LOP calculations
app/modules/time_leave/service.py accrual, balance, leave year
```

## What to do

1. Add `mutmut` as a dev dependency, configured for these paths
   only. Say in your report how long a run takes.
2. Run it. Report, per file: mutants created, killed, survived.
3. **List every survivor** with its line and what was changed.

A survivor is a change nobody noticed. Each one is either a test
we are missing or code that does not matter.

## Then fix the ones that matter

For each survivor, one line:

```
<file>:<line>  <the mutation>
   -> REAL HOLE (add the test)
   -> EQUIVALENT (the change has no effect, explain why)
   -> UNREACHABLE (dead code, say so)
```

Write tests for the real holes. Do not change production code to
make a mutant die unless the mutant exposed a genuine bug — and
if it did, that is the most valuable thing in this package, so
say so loudly.

Expect survivors around boundary comparisons: `>=` becoming `>`
in the half-day threshold, the full-day threshold, the permission
level ordering, the leave year boundary. Those are exactly the
places a test that only checks the middle of a range will miss.

## The one that matters most

`app/core/dependencies.py` and the level ordering. If a mutant
can turn `>=` into `>` in a permission check and no test fails,
then a user with exactly `view` where `view` is required may be
refused, or worse, a user with `view` may pass an `operate`
check, and nothing in the suite would tell us.

Report that file's result first.

## Gate

Backend suite once after the new tests, `TZ=UTC`. Summary line
verbatim. Do not leave a `MUTATION` marker anywhere —
`package_gate.sh` fails on it.

## Report

- the per-file mutant table
- every survivor with its verdict
- any real bug a mutant exposed
- how long a full run takes, so we know whether it can go in CI
- the full diff

Commit, push. No PR.
