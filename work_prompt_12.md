# work_prompt_12 — The 8 payroll run checks do not exist

Do `work_prompt_11.md` first. This is the next package after it,
and it is the most important one outstanding.

## The finding

You reported all 8 `payroll.gate_*` keys as GATE DOES NOT FIRE.
Confirmed, and it is worse than "a setting with no effect":

- all 8 are defined in `app/core/settings_catalogue.py`
- all 8 are rendered in
  `frontend/src/modules/settings/pages/CompanyLocalePage.tsx`,
  on a page titled **"Payroll run checks"** at
  `/settings/payroll-checks`
- **0 are read anywhere in `app/`**

Each one is a `choice` of `block` / `warn` / `off` with a default
of **`block`** and a description that reads:

> "Before a payroll run: block it, warn, or do not check."

So today the product tells an HR admin that eight checks are
running before every payroll run, set to block by default, and
not one of them is performed. A control either does the thing or
it is not there.

## What to build

Read the gate's value at the start of a pay run and act on it:

- `block` — refuse the run, naming that gate and what it found
- `warn`  — allow the run, record a warning the UI can show
- `off`   — do not check

One shared mechanism, not eight bespoke ones. Resolve all eight
settings once per run, run the checks, collect the results, then
decide. A run refused by a gate must leave no partial state.

The eight checks:

| key | the condition it must detect |
|---|---|
| `gate_auto_lines` | auto-generated pay lines present and unreviewed |
| `gate_pending_leaves` | leave requests still awaiting a decision in the period |
| `gate_pending_regularizations` | regularization requests still awaiting a decision |
| `gate_attendance_not_settled` | attendance for the period not settled |
| `gate_unresolved_attendance` | unresolved attendance rows in the period |
| `gate_pending_reimbursements` | reimbursements awaiting a decision |
| `gate_exits_without_fnf` | employees exited in the period with no full-and-final |
| `gate_missing_salary` | employees in the run with no salary structure |

Each gate's exact condition must match its catalogue `label` and
`description`. Where a label is ambiguous, implement the reading
that matches the data model and say in your report which reading
you chose and why.

## Scope — read this before you start

This is a feature package, not a fix. If the work is larger than
one clean change, **stop and say so rather than half-building
it.** A gate that half-fires is worse than one that does not
fire, because the first is believed.

If a condition cannot be detected with what the data model has
today, do not invent it and do not leave it silently passing.
Report it as:

```
<gate key> : CANNOT DETECT — <what is missing from the model>
```

and leave that gate unimplemented, visibly.

## Default behaviour matters

The default is `block`. Turning these on means every existing
company starts blocking pay runs on conditions that have been
ignored until now. Say in your report how many of the eight
would block a run on the seed data as it stands.

Do not change any default to make the rollout quieter. If the
defaults need revisiting, that is Neha's decision and she needs
the number first.

## Tests

Remove the skips in `tests/integration/test_config_effects_payroll.py`.
Each gate gets three tests:

- `block`: condition present, the run is refused, the error names
  that gate, no partial state remains
- `warn`: condition present, the run proceeds, a warning is
  recorded
- `off`: condition present, the run proceeds silently

Build the condition through the service layer — a real pending
leave, a real unresolved attendance row — never by setting the
gate's own flag.

Plus one test that company B, with no override, gets the
catalogue default.

## Gate

Full suite ONCE at the end, `TZ=UTC venv/bin/pytest -q -rs`.
Paste the summary line verbatim.

## Report

- one line per gate: `IMPLEMENTED` / `CANNOT DETECT (what is
  missing)`
- how many would block a run on current seed data
- any gate whose condition you had to interpret, and your reading
- the full diff

Do not push. Do not merge. Stop and wait.
