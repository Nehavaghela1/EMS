# work_prompt_14 — Build the 8 payroll run checks (Part B)

Part A is accepted. All 8 are DETECTABLE, and two would block on
current seed data: `gate_unresolved_attendance` and
`gate_missing_salary`. That is the expected shape — those two are
exactly the conditions a payroll run should stop for.

Build them.

## The mechanism

One shared path, not eight. At the start of a pay run:

1. resolve all eight settings in a single pass
2. run only the checks whose value is not `off`
3. collect every result before deciding anything
4. then act

Acting:

- any gate at `block` whose condition is present -> refuse the
  run. The error names **every** blocking gate and what each
  found, not just the first. An HR admin should fix all of it in
  one pass, not discover the next problem after each retry.
- gates at `warn` whose condition is present -> the run proceeds
  and each warning is recorded where the UI can read it back
- a refused run leaves no partial state

The conditions are the ones you identified in Part A. Use those.

## Where it runs

A pay run has stages. Put the checks where a user can still act
on the answer — at the point the run is started or advanced, not
after lines are computed. Say in your report which call site you
chose and why.

## The two that will block

`gate_unresolved_attendance` and `gate_missing_salary` will start
blocking runs that used to succeed, including in tests and on
seed data. That is correct behaviour, not a regression.

Where an existing test breaks because of it, fix the test's
**data** so the condition is not present. Do not switch the gate
off to make a test pass, and do not change a catalogue default.

If more than a handful of tests break this way, stop and report
the count before editing them.

## Tests

Replace the skips in
`tests/integration/test_config_effects_payroll.py`. Each gate
gets three:

- `block`: condition present -> run refused, error names that
  gate, no partial state
- `warn`: condition present -> run proceeds, warning recorded
- `off`: condition present -> run proceeds silently

Plus two across the set:

- two gates blocking at once -> the error names both
- company B with no override gets the catalogue default

Build every condition through the service layer. Never by
setting the gate's own flag.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Summary line verbatim.

## Report

- one line per gate: `IMPLEMENTED` / `CANNOT DETECT (why)`
- which call site the checks run at, and why
- how many existing tests needed their data fixed
- the full diff

Do not push. Do not merge. Stop and wait.
