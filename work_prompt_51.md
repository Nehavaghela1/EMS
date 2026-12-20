# work_prompt_51 — CI fails fast, and stops lying

Branch: `ci/51-fast-feedback`, from `main`.
One or two commits, push, open a PR. Never merge, never push to main.

**Do this before any other prompt in the queue.** It pays for itself
on the first mistake and every mistake after.

## The problem, measured

`.github/workflows/ci.yml` has **one job**, run in this order:

```
ruff → mypy → postgres/redis → setup.sh → alembic check
   → pytest  (20 to 28 minutes)
   → npm ci → npm run build
```

Two consequences:

1. **A TypeScript error is found after half an hour of passing
   Python.** This has already happened twice with one unused
   variable (`TS6133`). Each time cost a full run.
2. **The frontend is barely checked.** CI runs `npm run build` and
   nothing else. It does **not** run `npm run lint`. It does **not**
   run `vitest`. All 411 frontend tests are absent from CI — they
   run only when someone remembers locally. A broken frontend test
   reaches main today and nothing catches it.

## Part A — two jobs, in parallel

Split `ci` into two jobs that start at the same time:

**`frontend`** — node, `npm ci`, `npm run lint`, `npm run build`,
`npx vitest run`. No database, no Python. Should finish in about
two to three minutes.

**`backend`** — python, ruff, format check, mypy, postgres and
redis, `scripts/setup.sh`, `alembic check`, `pytest`.

Both run from the start. A TypeScript error now fails at minute two
while pytest is still going, instead of at minute twenty-eight.

Neither job needs the other, so **do not add `needs:`**. That would
put them back in sequence and undo the whole point.

Keep the npm and pip caches on their own jobs.

## Part B — the backend job fails fast too

Inside `backend`, before the full suite, run the quick ones:

```
pytest -q tests/unit tests/security tests/isolation
```

Those are fast and they catch the whole class of mistake that broke
recent runs: a new route nobody classified, a permission matrix
drifting, a tenant leak. A failure there stops the job in a couple of
minutes rather than twenty.

Then the full suite as today. Do **not** add `-x` to the full run —
Neha needs every failure from one run, not the first one.

## Part C — a preflight script the agent runs before every push

Add `scripts/preflight.sh`, and make it the rule: **nothing is pushed
until preflight passes.**

It runs, in this order, stopping at the first failure:

```
venv/bin/ruff check .
venv/bin/ruff format --check .
venv/bin/mypy app
venv/bin/alembic heads        # must be exactly one
cd frontend && npm run lint
cd frontend && npx tsc --noEmit -p .
cd frontend && npx vitest run
```

Every one of these is fast. Together, under three minutes. They
catch everything CI catches except the long pytest — including both
TypeScript errors that cost a full run each, and the multiple-heads
failure.

**`venv`, never `.venv`.** `.venv` is incomplete: it is missing
reportlab, python-docx, pillow, lxml and mutmut. Every "dependency
is missing" report in recent packages traced back to this. Put that
line in the script as a comment and in `CLAUDE.md` as a rule.

Make the script refuse to run if it detects it is inside `.venv`.

## Part D — one line in every future prompt

Add this to `CLAUDE.md`, under the development workflow, so every
package inherits it:

> Before any `git push`: run `scripts/preflight.sh` and let it pass.
> A push that fails CI on lint, types, a migration head or a frontend
> test is a push that skipped preflight. CI's long test run is for
> finding real failures, not typos.

## What NOT to do

- Do not make the two jobs depend on each other.
- Do not add `-x` to the full pytest run.
- Do not skip or silence a failing test to make a run green. A test
  that fails is doing its job; the nine failures in the 16 Dec run
  are the override work telling the truth.
- Do not reduce what CI checks in the name of speed. This package
  makes CI **faster to fail and stricter**, both at once.

## Verify it actually works

Prove each change rather than asserting it:

1. Push a deliberate TypeScript error on a scratch branch. Confirm
   CI fails in roughly two minutes, not twenty-eight. Record the
   time. Remove it.
2. Push a deliberately failing vitest test. Confirm CI now catches
   it — **today it would not.** Record that. Remove it.
3. Run `scripts/preflight.sh` on a clean tree and confirm it passes;
   break one thing of each kind and confirm it stops at that step.

Put the three timings in the report. A claim that CI is faster
without a before-and-after number is not a result.

## Report

- The two job definitions and their wall times, measured.
- The three experiments above, with timings.
- Confirmation that lint and vitest now run in CI, and what they
  caught the first time they ran against current main — if they
  catch something, that is a finding, so report it rather than
  quietly fixing it here.
- Confirmation that `CLAUDE.md` carries both rules: preflight before
  push, and `venv` never `.venv`.
