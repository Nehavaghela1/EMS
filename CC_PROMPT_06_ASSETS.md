# Claude Code — Package 6: Asset register, damage and recovery

Branch: `feat/assets-06-lifecycle`
Cut from `main` after package 5 has merged.

---

## 1. What already exists — do not rebuild it

Checked on `main` at `b3bb92a`. `app/modules/hr/models.py` already has:

**`Asset`** (line 962): `asset_code`, `name`, `category` (a plain string),
`purchase_date`, `purchase_amount`, `warranty_expiry`, `condition`,
`status`, `location_id`, `notes`.

**`AssetAssignment`** (line 978): `asset_id`, `employee_id`, `assigned_on`,
`assigned_by`, `returned_on`, `condition_out`, `condition_in`, `outcome`,
`recovery_amount`, `waived`, `waived_by`, `waived_reason`,
`fnf_override_amount`, `fnf_override_by`, `fnf_override_reason`, `notes`.

So the two-table design, the assignment history, the waive path and the
F&F override are **already built**. `frontend/src/modules/hr/pages/AssetsPage.tsx`
exists.

What is missing is everything below.

---

## 2. Categories as records, not a string

`Asset.category` is a free-text string today. Neha's requirement: the admin
creates asset categories.

New table `asset_categories` — `name`, `code`, `depreciation_rate_percent`
(Numeric), `useful_life_months` (Integer), `is_active`. `TenantBase`, RLS in
the same migration.

Add `category_id` to `assets` as a nullable FK. **Backfill** existing rows
by matching the string, create a category row for each distinct string
found, and leave the old column in place for one release. Do not drop it in
this migration.

---

## 3. Who may assign

Neha's rule: HR or a department head can assign, **but only when the admin
has granted it**.

This is the permission catalogue, not a new mechanism. Add keys in the
family of the existing `payroll.adjustments` and
`payroll.statutory_overrides`:

- `hr.asset_assign` — assign and return
- `hr.asset_damage_recovery` — decide a recovery amount
- `hr.asset_waive` — waive a recovery

Default the owner to `configure`. Default HR and manager to `none`, so an
owner must grant it deliberately. Say in your reply what defaults you set.

---

## 4. Depreciation

The system computes an item's current value from its purchase amount, its
category's depreciation rate and the elapsed time since purchase.

- Straight-line by default: `value = purchase_amount × (1 − rate × years)`,
  floored at zero.
- `Decimal`, `ROUND_HALF_UP`. Never float.
- Computed in the service and returned by the API. The frontend never
  calculates it (Rule 13).
- A category with no rate set returns the purchase amount unchanged, and
  the API says so in a field the UI can show.

---

## 5. The return and damage flow

This is Neha's detailed specification. Build it as written.

### 5.1 Employee submits

The employee chooses **which head** they are submitting the item to. The
submission records: the item, the chosen head, a condition note, and
**photographs**.

### 5.2 The head responds

That head sees: *this person says they submitted this item — did you
receive it?*

**Approve** — optionally with photographs, to record the condition on
receipt.

**Reject** — a reason is mandatory, and photographs may be attached.

### 5.3 Damage

On either path, if the item is damaged:

- A **dropdown** for the defect level
- Then **free text** for the detail
- Then **images**

### 5.4 The value decision goes up a level

Everything travels to the level above. That level sees:

- The item's purchase amount
- Its computed value after depreciation
- The defect level and the photographs
- The full handler history — first user, second user, every assignment

They choose:

- **Take charge** — the system proposes the recovery amount from the
  depreciated value; this level may **override** it, with a reason
- **Waive** — recorded with who and why (the `waived` columns already exist)

Then they choose where it is recovered from:

- **Deduction from salary** — if the person is not leaving
- **F&F** — if they are

### 5.5 It reaches payroll

Either choice writes into the next pay run as a deduction, with the amount
and the detail. Payroll already supports carry forward, part payment and
override — HR decides there. Do not duplicate that logic here; write the
deduction and let payroll own it.

### 5.6 New tables

`asset_returns` — `assignment_id`, `submitted_by`, `submitted_to_head`,
`submitted_at`, `condition_note`, `status` (`submitted`, `approved`,
`rejected`), `responded_by`, `responded_at`, `response_reason`.

`asset_damages` — `return_id`, `defect_level` (enum), `detail`,
`assessed_value`, `proposed_recovery`, `final_recovery`, `override_by`,
`override_reason`, `recovery_mode` (`salary_deduction`, `fnf`, `waived`),
`decided_by`, `decided_at`.

`asset_photos` — `return_id`, `stage` (`submission`, `approval`,
`rejection`, `damage`), `file_url`, `uploaded_by`, `uploaded_at`.

All `TenantBase`, all with RLS in the same migration.

---

## 6. The clearance link

`/assets/checklist-items/suppressions` exists in the backend with **no
frontend caller**. It is a department switching off a company clearance
item — the half of work prompt 53 the previous agent dropped silently.
Build its screen in this package.

Exit clearance must list every asset assigned to the leaver. Clearance does
not complete until each one is returned or waived.

---

## 7. Screens

Assets gets its own main navbar entry, with the scope sub-navbar from
package 3:

| Scope | Items |
|---|---|
| My Space | My assets · Request an asset · Return |
| Team | Team assets · Assign · Approvals |
| Organization | Register · Categories · Assignments · Damage · Depreciation |

Register uses the `SavedViews` component from package 2 (`entity="assets"`).

Permission rendering per package 1: a user without `hr.asset_assign` sees
no Assign control anywhere in the DOM.

No duplicate page header (package 2).

---

## 8. Tests

1. Creating an asset with a category sets `category_id`; the backfill
   migration maps every existing string to a category row.
2. Depreciation: a 50,000 asset, 20% a year, two years old, returns 30,000
   exactly as a `Decimal`.
3. A category with no rate returns the purchase amount, and the response
   flags that no rate was set.
4. The partial unique index holds: one asset cannot have two assignments
   with `returned_on IS NULL`.
5. Submitting a return records the chosen head and the photographs.
6. Rejecting without a reason is refused.
7. The defect level, detail and images are all stored and all returned.
8. Override: a proposed recovery of 30,000 overridden to 10,000 records the
   old value, the new value, who and why.
9. **A user without `hr.asset_waive` cannot waive. Granted it, the same
   user can. No code change between the two — only the grant.**
10. A recovery set to `salary_deduction` appears in the next pay run as a
    deduction with the right amount.
11. A recovery set to `fnf` appears in the F&F statement.
12. Exit clearance does not complete while an asset is outstanding.
13. A suppression hides a company clearance item for that department only,
    and leaves it in place for every other department.
14. An asset from another company returns **404**.
15. RLS on `asset_categories`, `asset_returns`, `asset_damages`,
    `asset_photos`.

Test 9 is the one that proves the permission work. Say in your reply that
nothing but the grant changed.

---

## 9. Gates

`scripts/preflight.sh`, once, at the end. `TZ=UTC` only. `venv`, never
`.venv`.

---

## 10. Rules

1. Backend first, then screens. A backend with no screen is not finished.
2. Three commits: categories and depreciation, the return and damage flow,
   screens. One pull request.
3. One migration for everything, with RLS, including the category backfill.
4. Money is `Decimal`, `ROUND_HALF_UP`. Never float.
5. Rule 13: never display a money figure the backend did not compute.
6. No heredocs. No `python -c`.
7. No `git checkout`, `switch`, `restore`, `reset`, `stash`.
8. Do not push until the full suite has passed in front of you.
9. Never merge.

---

## 11. Reply with

1. The migration filename and `down_revision`.
2. The permission keys you added and the default each role got.
3. How many distinct category strings the backfill found.
4. Confirmation that test 9 changed only the grant.
5. How the deduction reaches payroll — the exact call.
6. Any skipped test, by name.
7. The final line of preflight.

Stop and wait.


---

# STANDING RULES — these override anything above

Added 18 December 2026. Where this section and the top of the file
disagree, **this section wins**.

## S1. Which branch to cut from

This package's branch: **`feat/assets-06-lifecycle`**

The package before this one is on branch **`feat/payroll-05-run-wizard`**.

**How to decide, in order:**

1. Run `git fetch origin` and check whether `feat/payroll-05-run-wizard` is already
   merged into `origin/main`:
   `git branch -r --merged origin/main | grep payroll-05-run-wizard`
2. **If it is merged** — cut `feat/assets-06-lifecycle` from `origin/main`. Preferred.
3. **If it is not merged** — cut `feat/assets-06-lifecycle` from `feat/payroll-05-run-wizard`
   instead, and say so in your reply so the stack is on record.
4. Never cut from a branch that is behind the one before it, and never
   rebase a branch that something else is stacked on. If a rebase looks
   necessary, **stop and say so** instead of doing it.

Create the branch without `git checkout`, `switch`, `restore`, `reset` or
`stash`, as package 1 did.

## S2. Finish the job — do not stop at the first obstacle

Carry this package through to a **green full suite**, then push. Do not
hand back a half-finished branch because a step was awkward.

**Local database problems are yours to fix, not Neha's.** Specifically,
you are authorised to:

- Drop and recreate the **test** database `ems_pro_test`
- Run `alembic upgrade head` on the dev database
- Re-stamp a database whose alembic revision disagrees with its tables

These are throwaway local databases. Recreating them is routine. Do it and
carry on; do not ask permission for these.

**You are still never authorised to:** touch `.env`, print or log a
secret, run `git checkout` / `switch` / `restore` / `reset` / `stash`,
force-push, or merge anything.

If a genuine blocker remains after you have tried — something that needs a
decision only Neha can make — say exactly what it is, what you tried, and
what you need. One clear question, not a list.

## S3. Push when green

1. Run the full gate once: `scripts/preflight.sh` (which includes
   `TZ=UTC venv/bin/pytest -q -rs`).
2. **Only when it is green**, push the branch:
   `git push -u origin feat/assets-06-lifecycle`
3. Report the final line of the suite and the pushed branch name.
4. **Never merge.** Neha opens and merges the pull request.

Do not push on a suite you have not watched pass. Do not push after fixing
one failure and assuming the rest hold.

## S4. What happens next

After this branch is pushed and its CI is green, the next package is:
**Package 7 (CC_PROMPT_07_CHAT.md)**

Neha starts that in a **new conversation**. You do not start it yourself.

## S5. Commit count

Two or three commits is the guide, not a rule. If the work genuinely has
four natural parts, four commits is fine — say why in your reply. One pull
request either way.

## S6. One full run. Do not re-run the suite to chase a failure.

The backend suite is **3,371 tests and takes about 19 minutes**. CI takes
about 22 for the same reason. Re-running it to see whether a failure goes
away costs 19 minutes and proves nothing.

Run it **once**. If it comes back with a small number of failures, work out
whether they are yours **before** doing anything else:

```
git diff --stat main..HEAD -- app alembic tests
```

**If that is empty, the failure is not yours.** A frontend-only branch
cannot break a backend test.

Then, in this order — none of these costs more than a minute:

1. Run the failing file alone. If it passes, the failure is order- or
   state-dependent, not a real break.
2. Run the failing file after the files that precede it. If it passes, the
   same conclusion.
3. Recreate `ems_pro_test` and run the failing file again.

If all three pass, **record the failure by name in your reply, say what you
ruled out, and push.** Do not re-run the full suite.

### Known pre-existing flake — do not chase it

`tests/integration/test_config_effects_attendance.py::test_locale_date_format`
failing with:

> No EPF rate is in force on 2026-11-01; ask the platform administrator to
> add it.

`tests/rules/test_5_4_payroll_runs.py` is marked `committed_rates`: it
**commits** its own platform rate rows and closes open ones by setting
`effective_to`. Committed rows are not rolled back, so they survive into
every later test in the session and into later runs against the same
database. A later test that needs an EPF rate in force for November 2026
then finds none.

This is a pre-existing test-isolation defect. Treat it as not yours unless
your branch changes payroll or statutory rates. Name it in your reply and
move on.

## S7. Database work the agent owns

Recreating `ems_pro_test` is routine — do it without asking.

**The dev database is different.** It may hold tables from unmerged feature
branches, and dropping it destroys work that exists nowhere else. Never
drop the dev database. If `alembic check` reports drift that comes from an
unmerged branch's tables, point alembic at the freshly recreated test
database and run the gate there instead. Say in your reply that you did so
and why.

## S8. Leave a handoff note, then compact

The next package runs in a **fresh conversation** with none of this
context. Before you finish, append a short entry to `PACKAGE_LOG.md` in
the repo root (create it if it does not exist).

Keep it under 20 lines. It is a note for the next agent, not a report for
Neha — she already has your reply.

```
## Package <n> — <name>
Branch: <branch>            Cut from: <main | previous branch>
Status: pushed green | pushed with known flake | stopped
Commits: <hash> <one line> (one per commit)
Suite: <final line of the run>

New shared code others must use, not rebuild:
- <path> — <one line on what it does>

Decisions the next package inherits:
- <one line each>

Known problems left open:
- <one line each, or "none">
```

Rules for the entry:

- **Name every shared component you added**, with its path. Package 1 added
  `Can.tsx` and `useCanEdit.ts`; package 2 adds `SavedViews`. The next
  agent must find these rather than build a second one.
- Record a decision only where the next package would otherwise guess
  differently.
- Never write a secret, a URL with credentials, or a database password.
- Do not restate the prompt. The next agent reads its own prompt file.

Commit `PACKAGE_LOG.md` with your last commit on the branch.

Then run `/compact` so the conversation does not carry the whole build into
whatever comes next.

## S9. Never stop to ask. Write it down and keep going.

Neha may be asleep or away. A question that waits for her costs a night.

**First: do not raise a blocker you can settle yourself.** Anything in the
code, in this prompt file, in `UI_REBUILD_SPEC.md` or `PERFORMANCE_SPEC.md`
is yours to read. A local database, a flaky pre-existing test, a test whose
fake user needs grants, a lint or type error in your own work — all yours.

When you genuinely cannot settle it, append to `BLOCKERS.md` in the repo
root (create it if missing), in exactly this format:

```
## B<n> — <package> — <one-line question>
Raised: <date>
Blocking: <what cannot be finished without an answer>
Tried: <what you read or ran to answer it yourself>
Options:
  A. <option> → <consequence>
  B. <option> → <consequence>
Chose: <A or B> — PROVISIONAL
Reason: <one line>
Undo: <exactly how to reverse this if Neha picks the other one>
Status: OPEN
```

Then decide which kind it is:

**Reversible** — a naming choice, a layout, which of two permission keys
fits, where a setting lives. **Take the most reasonable reading, mark it
PROVISIONAL, and carry on.** Do not pause. The `Undo:` line is what makes
this safe, so write it properly: name the files and what to change back.

**Irreversible, or expensive to undo** — a migration that drops or renames
a column, deleting data, anything that changes another package's shape.
Do **not** guess. Write `Chose: none — STOPPED`, finish whatever else in
the package does not depend on it, push what is green, and move to the next
package.

Never stop the whole run for one blocker. Stop only the part that cannot
proceed.

When Neha answers, she edits the entry to `Status: ANSWERED` with her
decision underneath. A later package that sees an OPEN blocker from an
earlier one must read it before touching the same area.

## S10. At most three full-suite runs. Three must be green.

The full suite is 19 minutes. You get **three runs per package, maximum**.
Never more. S10 overrides S6 where they differ.

**Run 1 — the gate.** Green → push. Done.

If it fails, triage with S6 first. Those checks cost under a minute each:
is the failure in code this branch touched (`git diff --stat main..HEAD --
app alembic tests`), does the file pass alone, does it pass after its
predecessors. Fix whatever is genuinely yours.

**Before run 2, always recreate `ems_pro_test`.** This is not optional and
it is the single most useful thing you can do between runs.

CI starts from an **empty database on every run**. Your local test database
does not: tests marked `committed_rates` commit platform rate rows that are
never rolled back, so state piles up from one run to the next (S6's EPF
failure). A full run on a dirty database is not the run CI will do. A fresh
one is.

**Run 2 — fresh database, plus your fixes.** Green → push.

**Run 3 — the last one.** It must be green.

**If run 3 is not green: do not push.** Append to `BLOCKERS.md` (S9) with
every failing test by name, what you ruled out, and what you think is
wrong. Then stop that package and move to the next one that does not
depend on it.

### The rule that actually saves the time

**Every run must follow either a fix you made or a fresh database.** Never
spend 19 minutes to see whether a failure happens again. If you have
changed nothing and the database is already clean, a second run tells you
nothing you did not know.

Say in your reply how many full runs you used and what changed before each.
