# work_prompt_57 — main is red. Fix it before anything else.

**Do this before 56 and before 54.** PR #163 was merged while its CI
was failing, so `main` is broken. Every branch cut from main now
starts broken, and every CI run from here inherits these failures.

Branch: `fix/57-main-green`, cut from **current main**. Push and
open a PR. Never merge, never push to main.

Run CI #703 is the reference: https://github.com/Nehavaghela1/EMS/actions/runs/49775707173

## 1. Backend: exit code 255 after 1m 23s

This is the serious one. A real backend run takes about 22 minutes.
1m 23s means it crashed near the start, at or just after database
setup — `alembic check` or `pytest (fast)`.

**It is not multiple alembic heads.** I checked main: there is
exactly one head, `9fc0ad247297`. So look elsewhere.

Reproduce it locally, in this order, and **paste the real output of
each**:

```
scripts/setup.sh
alembic check
pytest -q tests/unit tests/security tests/isolation
```

The most likely cause is `alembic check` finding that the models no
longer match the migrations — the same class of failure that cost
three CI runs earlier this week. WP53 added `department_id` to
`clearance_checklist_items`, and #162 and #163 merged separately, so
the model metadata and the migration chain may have drifted.

Fix the cause, not the symptom. **Do not** make `alembic check`
pass by editing the check out of CI.

## 2. `ClearanceChecklist.test.tsx:26` — the test is stale, not the code

```
expected "addChecklistItem" to be called with: [ 'finance', 'Loan cleared' ]
Received: [ "finance", "Loan cleared", null ]
```

WP53 gave `addChecklistItem` a third argument — the department, null
meaning company-wide. The behaviour is correct. This test was
written before that and was never updated.

Update the test to expect the third argument. While you are there,
**add a case that passes a real department id**, so the new argument
is actually covered rather than only tolerated.

## 3. `Announcements.test.tsx:174` — the published badge is missing

```
Unable to find an element with the text: 1 published
```

Owner dashboard, published badge. From the DOM in the run, the
Dashboard tab is active and the widget grid renders, but no badge
with that text exists.

Find out whether the badge was removed, renamed, or is rendering
somewhere the test does not reach. **Say which, in the report.**

If the badge genuinely should be there, restore it. If it was
deliberately replaced by the `{announcements.length} updates` badge
during the CustomizableDashboard rework, then the test needs
updating to match — but say so explicitly and show the diff.

**Do not weaken a test to make it pass.** If the owner used to see
how many announcements are published, the owner must still see it
after this fix.

## Gate

Under `TZ=UTC`, using **`venv`, never `.venv`**:

- `scripts/setup.sh`, then `alembic check` — clean
- the **full** backend suite once — green
- `npm run lint`, `tsc -b && vite build`, the **full** vitest run —
  green

All watched, locally, before you push. The last three pushes went
out on unverified fixes; that is what put red code on main.

## Report

- The exact command that produced exit 255 and its real output.
- The root cause, in one sentence.
- For failure 3: removed, renamed, or unreachable — which one.
- Confirmation you watched both suites pass locally, with the
  commands.
- **Nothing else.** Do not start 56 or 54 in this branch.
