# work_prompt_54 — Company assets, end to end

Branch: `feat/54-asset-register`, stacked on main once 53 is merged.
Never merge, never push to main.

Nothing for assets exists in the repo today — no model, no table, no
route, no screen. Read this whole prompt before writing anything.

## Build order — this is not negotiable

**Backend first, and prove it before any screen is written.**

1. Part A — models, migration, service, routes.
2. Part B — clearance and F&F wiring.
3. Part C — the department opt-out.
4. **Stop. Run the full backend suite. Break each new test one at a
   time. Run mutmut on the asset service. Commit.**
5. Only then the screens, in a second commit.

A screen built over an unproven service hides the service's bugs
behind a loading spinner. Do not start Part D until step 4 is done
and the mutmut output is real output, not a sentence saying it was
not run.

## Why this exists

Exit clearance shows every item to every employee. Housekeeping is
asked to return a laptop they were never given, and HR cannot sign
off until someone ticks it. The fix is not a cleverer checklist — it
is knowing what the person actually holds.

Neha's words: HR gives the laptop, HR records it against that
employee, and at exit "Return laptop" appears **only because that
employee has one**. ID card the same. Nothing guessed from
department, nothing hardcoded.

## Part A — the asset register

Two tables, not one. An asset is a thing the company owns; an
assignment is a period during which a person held it. Keep the
history — who held a laptop before is a real question.

**`Asset(TenantBase)`** — `assets`

- `asset_code` — serial or tag. **Unique per company.** Required.
- `name`, `category` — category from a catalogue, not an enum frozen
  to one industry. Laptops, ID cards, SIM cards, uniforms, tools and
  safety kit are all assets.
- `purchase_date`, `purchase_amount` (Decimal, nullable),
  `warranty_expiry` (nullable)
- `condition`, `status`
- `location_id` (nullable)
- notes and the usual audit columns

**`AssetAssignment(TenantBase)`** — `asset_assignments`

- `asset_id`, `employee_id`, `assigned_on`, `assigned_by`
- `returned_on` (nullable — null means they still hold it)
- `condition_out`, `condition_in` (nullable)
- `outcome` when closed: returned / lost / damaged
- `recovery_amount` (Decimal, nullable)
- `waived` (bool, default false) and `waived_by`, `waived_reason`
  — follow the shape of `notice_waived` on the resignation model,
  which already does exactly this
- notes

Rules:

- **An asset has at most one open assignment.** Enforced in the
  database — a partial unique index on `asset_id` where
  `returned_on IS NULL` — not only in the service.
- `status` on `Asset` is derived from the open assignment. If you
  cache it on the row, the service keeps it true; say in the report
  which you chose.
- `purchase_amount` and `recovery_amount` are `Decimal` with explicit
  `ROUND_HALF_UP`. Never float.
- **Currency from the country's payroll pack.** No rupee sign
  anywhere in model, service or screen. The prompt 36 gate applies.
- Both tables inherit `TenantBase` and get an RLS policy **in the
  same migration**.
- Another tenant's asset is **404, not 403**.

## Part B — clearance, recovery, waiver and override

An exiting employee's clearance lists **every asset still open
against them**, one line each, on top of the normal checklist. IT
clearance cannot be signed off while any line is unresolved.

Resolving a line means one of:

- **Returned** — `returned_on` set, `condition_in` recorded.
- **Lost** or **damaged** — outcome recorded, with a
  `recovery_amount` where the company is recovering the cost.
- **Waived** — the company writes it off. `waived` true, with who
  waived it and why. A waived line blocks nothing and recovers
  nothing.

A recovery amount reaches **full-and-final settlement** as a
deduction. The F&F path already exists — `calculate_fnf` at
`app/modules/hr/service.py:2762`, `_calculate_fnf` at :2462. Wire it
there. If that turns out to be a larger change than it looks, say so
in the report with what you found; do not half-wire it.

**The F&F figure can be overridden.** If an asset is damaged and the
real cost differs from what was recorded, the recovery amount on the
settlement can be edited. An override:

- records the old value, the new value, who changed it and why
- never silently replaces a computed figure — the settlement shows
  that it was overridden, and from what
- is itself a `Decimal`, computed and returned by the backend
  (**Rule 13**: the screen never shows a money figure the backend did
  not compute, and an overridden figure is still a backend figure)

## Who may waive and override — a real permission, not a role check

Waiving an asset and overriding an F&F figure are **money
decisions**. Neha's rule: the admin can do it, and **if the admin
grants HR the permission, HR can do it too**.

So this is a catalogue permission, not `if role == "admin"`. The
pattern already exists — `payroll.adjustments` and
`payroll.statutory_overrides` in `app/core/permission_catalogue.py`
are the same kind of thing. Add a key in that family for asset
recovery decisions, at the level and scope the catalogue uses, so an
owner can grant it to HR from the existing permissions screen with
no new machinery.

- Issuing and returning an asset is ordinary HR work and needs no
  special grant.
- **Waiving** and **overriding the F&F figure** need the new
  permission.
- Every waiver and every override is audit-logged with the actor.

## Part C — the department opt-out

53 shipped per-department checklist items but left company-wide
items forced on every department, with Remove merely hidden. Neha's
answer: an admin **can** switch a company-wide item off for one
department.

A department may suppress a company-wide item for itself. The
company item stays; the suppression is per department and
reversible. The screen shows a suppressed item as suppressed, not
absent, so an admin can see what they turned off and put it back.

## Tests — Part A to C, before any screen

- A1 an employee with no assets sees no asset lines, and clearance
  signs off exactly as it does today.
- A2 an employee holding two assets cannot have IT clearance signed
  off until both are resolved.
- A3 a returned asset has no open assignment and can be issued to
  someone else; a second open assignment on the same asset is
  rejected **by the database**.
- A4 a recovery amount reaches F&F as a deduction, with the right
  sign, computed by the backend.
- A5 another tenant's asset and assignment are both 404.
- A6 a waived asset blocks nothing and recovers nothing, and the
  waiver records who and why.
- A7 a user **without** the new permission cannot waive and cannot
  override — and a user granted it **can**, with no code change.
- A8 an override records the old value, the new value, the actor and
  the reason, and the settlement shows it was overridden.
- C5 a suppressed company item does not block sign-off for that
  department's employees, and still blocks it for every other
  department.
- C6 un-suppressing restores it.

## Part D — screens, only after step 4

- **Asset register** — list with search by code and name, filters by
  category, status and location; create and edit. The one-open-
  assignment rule is visible, not discovered through an error.
- **Issue and return** — issue to an employee, return, record lost
  or damaged with a recovery amount, waive with a reason. The waive
  control is **absent** for a user without the permission, not
  present and failing (**Rule 14**).
- **Employee profile** — what this person holds now, and what they
  held before.
- **Exit clearance screen** — open assets, each resolvable inline.
- **F&F** — the asset deduction line, and the override, with the
  original figure visible where one was overridden.

All on the `shared/ui` primitives from 46. No inline styles, no raw
`<select>`. Money and dates through the country helpers from 34.

## Gate

`scripts/preflight.sh` before pushing. Under `TZ=UTC`, using
**`venv`, never `.venv`**: ruff, format, mypy, one alembic head, the
**full** backend suite once, frontend lint, build, the **full**
vitest run. Plus the greps from 36, 46 and 47.

Then the break-each-test pass, the MUTATION grep empty, and **mutmut
on the asset service**. `venv/bin/mutmut` exists and has existed
since before package 40; seven packages have now shipped without it.
If it genuinely will not run, paste the exact command and the exact
error.

Name every skipped test. No heredocs, no `python -c`.

## Report

- The two tables, and how `status` stays true against the open
  assignment.
- The permission key you added, and how an owner grants it to HR.
- Whether `recovery_amount` reaches F&F, read from the code, and how
  an override is recorded.
- All eleven tests, and the real mutmut output.
- The migration's effect on existing companies: none.
- Anything you found in clearance or F&F that is broken rather than
  missing.
