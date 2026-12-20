# Build queue — work through this in order

Every prompt below is already written in the repo root. Do them
**one at a time, in this order**. Do not start the next one until
the one before it is merged into main.

## The rule that matters

For each package:

1. Cut the branch from **current green main** — not from the
   previous package's branch. Stacked branches are what put red
   code on main on 16 Dec.
2. Build it.
3. Run `./scripts/preflight.sh` with **no flags**. It is a strict
   superset of CI, so if it is green, CI is green. Fix every
   failure in one pass; never push after fixing one.
4. Push, open the PR, and **stop**. Report, and wait.
5. Neha merges. Only then start the next package.

`--fast` is for mid-work only. The gate before pushing is the full
run, and the report must say which was used.

Do not open two PRs at once. Do not stack. Do not merge — Neha
merges.

## The order

### 1 — `work_prompt_59.md` (running)
Preflight becomes a strict superset of CI, plus the backend
failures and the `ChecklistItem` type. Lands with PR #164.

### 2 — `work_prompt_49.md`
Tabbed employee profile, celebrations, and **the 11 performance
routes that have no screen** — the appraisal doing-flow.

This comes before performance on purpose. Those 11 routes are
part of the same flow package 58 builds on. Building 58 while
they stay unreachable means building on top of a gap.

### 3 — `work_prompt_52.md`
Settings reachability. `privacy.*` (4 settings) and `profile.*`
(6 settings) have **no screen at all** — working backend nobody
can reach. The Part C test already exists and names the keys.

`profile.self_editable_fields` is in that list, and it is the
feature Neha asked for separately without knowing it was already
built behind no screen.

### 4 — `work_prompt_58.md`
Performance package 1: the appraisal template, multi-rater and
reviewer levels. Read `PERFORMANCE_SPEC.md` and
`PERFORMANCE_BUILD_PLAN.md` first — the plan has seven packages
and 58 is the first.

### 5 — `work_prompt_56.md`
Home tab default and its remembered value, the six raw `<select>`
on GroupsPage, and the inline styles in `CustomizableDashboard`
and `DashboardPage`.

### 6 — `work_prompt_54.md`
Company asset register, with the clearance and F&F wiring, the
waiver, the override, and the permission that lets an owner grant
it to HR.

### 7 — `work_prompt_50.md`
Chat. Text only. Nothing exists for it today — no model, no
screen.

## After 58

Packages 59 through 64 of the performance build are described in
`PERFORMANCE_BUILD_PLAN.md`. They are not written as prompts yet.
Ask before starting any of them.

## Standing rules, every package

- Backend first, proved, then screens. Full suite green, break
  each new test one at a time, mutmut on the new service — before
  a screen is written.
- Every package includes its frontend. There is no fix-later list.
- Nothing hardcoded to one country. Money is `Decimal` with
  explicit `ROUND_HALF_UP`.
- Every tenant table inherits `TenantBase` with its RLS policy in
  the same migration. Another tenant's record is 404, not 403.
- Rule 13: no money figure on screen the backend did not compute.
  Rule 14: a control either does the thing or it is not there.
- `venv`, never `.venv`. `TZ=UTC`. No heredocs, no `python -c`.
- Name every skipped test.
