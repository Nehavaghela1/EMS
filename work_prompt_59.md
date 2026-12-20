# work_prompt_59 — Preflight does not run the tests. That is the whole problem.

Do this before anything else.

Branch: `fix/59-preflight-matches-ci`, cut from
`fix/57-main-green` so it lands with PR #164. Push, do not merge.

## The root cause, measured

`scripts/preflight.sh` is 36 lines. It runs:

```
ruff check · ruff format --check · mypy app · alembic heads
frontend lint · tsc --noEmit · vitest
```

`.github/workflows/ci.yml` also runs **three things preflight
does not**:

| CI runs | preflight |
|---|---|
| `alembic check` | only `alembic heads` — counts heads, never compares models to migrations |
| `pytest -q tests/unit tests/security tests/isolation` | **nothing** |
| `pytest -q -rs` — the full suite, 3342 tests | **nothing** |
| `npm run build` (`tsc -b && vite build`) | `tsc --noEmit -p .` — a different, narrower check |

**Preflight runs zero backend tests.** So "preflight passed" has
never meant the backend passes. It could not have. Every green
preflight today was true and meaningless, and CI found the real
state 25 minutes later.

The `tsc` difference is the same bug in the frontend half:
`tsc -b` builds through project references and checks test files
that `tsc --noEmit -p .` never reaches.

## 1. Make preflight a strict superset of CI

Edit `scripts/preflight.sh` so it runs **every** check CI runs, in
CI's order, using **the same commands** — not reimplementations,
so the two cannot drift again.

Add, in the right places:

```
venv/bin/alembic check
venv/bin/pytest -q tests/unit tests/security tests/isolation
venv/bin/pytest -q -rs
```

and replace the `tsc --noEmit` line with:

```
(cd frontend && npm run build)
```

Keep `alembic heads` — one head is still worth checking, and it
fails faster than `alembic check`.

Yes, this makes preflight take about 30 minutes. **That is the
point.** Thirty minutes locally, where you can fix everything in
one pass, replaces a 25-minute CI run that finds one failure at a
time.

Add a `--fast` flag that skips the full `pytest -q -rs` for use
mid-work. **The flag must not be the default**, and the report
must say which mode was run.

## 2. Fix the backend failures

Run #704 shows `9 failed, 3333 passed`.

**Start from this list.** These are every distinct `FAILED` line
across today's CI logs. They span several runs, so some may
already be fixed — confirm against a fresh local run before
touching any of them. Do not assume all of these are still red,
and do not assume this list is complete.

Grouped, because the grouping is the diagnosis:

**Multi-country (6)** — `tests/rules/test_27_second_country.py`
C1 AE runs payroll end to end · C2 AE offered no Indian scheme ·
C5 statutory lookups never cross a country · C6 bank details
follow the country · C6b India still needs its IFSC ·
C7 UAE end-of-service gratuity

**Resignation notes (5)** —
`tests/rules/test_10_4_resignation_notes.py`
N1 · N2 · N2b · N3 · N6

**Regularization (4)** — `tests/rules/test_4_3_regularization.py`
R3 409 on a second pending request · R4 (two) · R5 reject reason

**Timezone and locale (6)** —
`tests/integration/test_config_effects_timezone.py` (4: company
today for due exits, education future date, holidays default
year, probation due soon) and
`tests/integration/test_config_effects_attendance.py` (2: locale
date format, locale name display)

**Permissions (8)** — `test_1_8_permission_guard.py` (payroll and
time_leave routers) · `test_permission_equivalence.py` (2) ·
`test_route_access_matrix.py` (2) ·
`test_attack_surface.py::test_employee_cannot_regularize_attendance` ·
`test_frontend_default_grants.py`

**Regions (3)** — `test_5_2_regions.py` (2) ·
`test_5_9_rate_updates.py::test_R10`

**Import/export (2)** — `test_6_6_import_export.py` I5, I9

Fix them **all in one pass**, then run the full suite again. Do
not fix one and push.

For each: say whether it is a real regression, or a stale test
never updated when behaviour changed. Those need different fixes
and the difference matters.

The permissions cluster and the multi-country cluster are the two
worth reading carefully — several tests failing together in one
area usually means one cause, not six.

## 3. Fix the frontend type error

`frontend/src/modules/hr/api.ts:740`:

```ts
export interface ChecklistItem {
  id: string;
  function: ClearanceFunction;
  label: string;
}
```

WP53 added `department_id` to the model, migration, schema, router
and page — never to this type. `tsc -b` rejects the test that
passes it.

Add `department_id`, nullable, null meaning company-wide.

Also add `inherited`. `ClearanceChecklistPage.tsx` currently reads
it through an inline cast:

```ts
(i as ChecklistItem & { inherited?: boolean }).inherited
```

That cast exists **because the type is wrong**. Put the field on
the type and delete the cast. A cast covering a missing field is
the same bug, one step further along.

## 4. Prove the gate works

Before fixing anything in steps 2 and 3, run
`./scripts/preflight.sh` and watch it **fail** — on the backend
tests and on `ChecklistItem`.

If it passes, step 1 did not work. Say so and stop. Do not carry
on, and do not push.

Then fix, and run it green.

## Gate

`./scripts/preflight.sh` with no flags, green, watched, locally.
After step 1 that command *is* CI. Nothing else needs running.

## Report

- The list of every difference you found between preflight and
  `ci.yml`, and the final preflight file.
- Confirmation preflight **failed before** the fixes and passed
  after — this is the point of the whole prompt.
- All nine backend failures by name, each with its error, and
  whether it was a real regression or a stale test.
- Any other place in the frontend where a cast covers a type that
  does not match its API. **List them, do not fix them here.**
