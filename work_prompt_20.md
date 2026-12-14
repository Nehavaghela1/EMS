# work_prompt_20 — Finish everything outstanding

Three things left. Do them in this order. Commit after each.

First: `tests/integration/test_config_effects_payroll.py` is
uncommitted. Commit it with the gate work before starting.

---

## Part A — the last 38 timezone sites

`company_today()` is now used in 34 places. **38 raw
`utcnow().date()` calls remain**, by file:

```
app/modules/hr/service.py          7
app/modules/platform/service.py    5
app/modules/payroll/service.py     5
app/modules/projects/service.py    4
app/modules/hr/schemas.py          4
app/modules/performance/service.py 3
app/workers/tasks/hr.py            2
app/modules/identity/service.py    2
```

Same rule as before: convert only where the date is **a
calendar day a user sees or a calculation uses**. An audit
timestamp, a `created_at`, a token expiry stays UTC and
converting it would be a new bug.

Three that need thought rather than a swap:

- **`hr/schemas.py` (4).** Pydantic validators have no session
  and no company id. You solved this once in batch 1 — use the
  same approach and say what it was.
- **`workers/tasks/hr.py` (2).** A background job spans
  companies. Resolve per company inside the loop, cached.
- **`platform/service.py` (5).** Partly super-admin surface
  across companies. Where a date is genuinely platform-wide,
  UTC is correct. Say which of the five fall that way.

Every converted site needs a test that the date moves with
`locale.timezone`. For any left on UTC, a line in the report
saying why.

End of Part A: report the remaining count and what each
survivor is. Every one should be a deliberate decision.

---

## Part B — two settings that do nothing

`locale.date_format` and `locale.name_display` are in the
catalogue, on screen, and read by **no code at all**. An owner
sets them and nothing changes.

Wire them:

- **`locale.date_format`** — every date the backend renders for
  a human (payslip, letter, exported file, PDF) uses the
  company's format. Not dates in JSON responses: those stay
  ISO and the frontend formats them.
- **`locale.name_display`** — every place a full name is built
  from first and last follows the configured order.

One helper each, in `app/core/`, beside `company_today`. Do not
scatter the logic.

Then remove the skips from the two tests in
`test_config_effects_attendance.py` and prove the output
changes with the setting.

If either turns out to belong on the frontend rather than the
backend, say so with your reasoning and leave the skip with
that reason instead.

---

## Part C — the frontend ignores the permission matrix

The biggest remaining gap, and the slowest. Read it all before
starting.

The backend runs on the permission matrix: 271 routes, keys,
levels and scopes. The frontend does not. It checks hardcoded
roles:

```
hasPermission        1 file  (ProjectDetailPage.tsx) of 58 pages
user?.role === ...   83 occurrences across 9 files
<Protected roles>    all 65 routes
```

So an owner who sets a permission to `none` still sees the
button; it fails with a 403 when clicked. An owner who grants
`configure` to someone whose role is hardcoded out still sees
nothing. Neither matches what the settings screen told them.

### C1 — one hook

A single `useCan(key, level, scope?)` reading the signed-in
user's permissions, mirroring the backend's resolution exactly:
level ordering none < view < operate < configure, scope
ordering own < team < department < location < company.

Resolve it the same way the backend does. If the frontend
cannot see the user's resolved permissions today, add the
endpoint that returns them and say so.

### C2 — route guards

Replace `<Protected roles={[...]}>` with a permission-based
guard. Where no permission key fits a route, leave it on roles
and list it in the report — do not invent a key.

A user who cannot open a route should see **a clear "You do not
have access to this"**, not a silent redirect to their
dashboard, which is what `RoleGuard` does today.

### C3 — controls

Replace the 83 role checks with `useCan`. A control the user
cannot use is **not rendered**. Not disabled, not hidden behind
a tooltip — absent. A control either does the thing or it is
not there.

### C4 — a 403 never looks like a crash

`api-client.ts` rethrows a 403 with no handling, so each page
shows whatever its own error state shows. Add one handler: a
403 from any call renders "You do not have access to this",
not a generic error.

### C5 — tests

There are currently **zero** frontend tests touching
permissions.

- `useCan` for each level and scope pairing
- a user without the key does not see the control
- a user with the key does see it
- a route the user cannot open shows the access message
- a 403 response shows the access message

### Scope

C is large. If it will not land as one clean change, do C1, C4
and C5 first, report, and stop. A half-converted frontend where
some screens use the matrix and others use roles is worse than
today's consistent-but-wrong state.

---

## Gate

Backend suite once under `TZ=UTC venv/bin/pytest -q -rs`.
Frontend `npm run build` and the frontend suite once.
Both summary lines verbatim.

## Report

- Part A: remaining count and each survivor
- Part B: wired or belongs on the frontend, with reasoning
- Part C: what landed, what you stopped before, routes left on
  roles
- the full diff

Commit after each part. Push `phase/10.3-settings-nav` at the
end if green. Never main. No PR, no merge.
