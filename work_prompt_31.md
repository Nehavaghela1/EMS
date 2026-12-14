# work_prompt_31 — Where you stopped, and what to do first

You stopped at about 23:59 on 13 December, mid-way through
`work_prompt_26`. Nothing in the repository has changed since.
This file is the state as found at 02:16.

## What is on disk, uncommitted, on `wp/26-performance-config`

```
NEW   alembic/versions/e6f1a4b8c3d5_performance_questions.py
NEW   app/db/seed/performance_questions.py
NEW   frontend/src/modules/settings/pages/PerformanceSettingsPage.tsx
NEW   tests/rules/test_26_performance_questions.py
MOD   app/modules/performance/{models,repository,router,schemas,service}.py
MOD   frontend/src/modules/performance/api.ts
MOD   tests/security/{route_permissions,route_policy}.py
```

`PerformanceQuestion` exists in `models.py`. The migration
descends from `d5e9f3a7b2c4`, so the chain is single-headed.
You updated `route_policy.py` in the same pass, which is right.

No test has run since 21:41. Nothing is committed.

## Do these in order

### 1. Finish 26 and commit it

Pick up where you left off, run only this package's tests, commit
and push `wp/26-performance-config`.

### 2. Fix CI #646 on `wp/25-employee-fields`

Still red, still at `5f672b9`, untouched since it failed.
`work_prompt_29.md` asked for this and it was skipped.

This matters more now than it did: 26 is stacked on 25, so three
packages are built on a branch whose CI is failing. Pull the log
with `gh`, fix the cause, push.

The migration chain is clean, so it is something else. A local
pass with a CI failure usually means a fresh-database or
dependency assumption.

### 3. The last 6 role checks

`user?.role ===` appears 6 times in `frontend/src`, down from 83.
Convert them with `useCan`, or state per case why a permission
cannot express it.

### 4. Then `work_prompt_27.md`

Its first half — the list of every place India is assumed rather
than looked up — matters more than the UAE pack itself. Report
that list before writing the pack.

## What was checked while you were stopped

A browser pass over 29 routes as the owner: zero console errors,
zero crashes, zero "page not found", zero access-denied screens,
no horizontal overflow. The product is in good shape. Details in
`work_prompt_30.md`.
