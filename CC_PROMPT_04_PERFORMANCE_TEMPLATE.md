# Claude Code — Package 4: Recover and finish the appraisal template

Branch: `feat/perf-04-appraisal-template`

**Read section 1 before anything else. This package is not a build from
scratch. It is a recovery.**

---

## 1. The work already exists on an unmerged branch

An earlier agent built this. The branch is
**`origin/feat/58-performance-templates`** and it was never merged.

Verified on 18 December 2026. It contains **3,753 insertions** across 24
files, including:

| File | Lines |
|---|---|
| `alembic/versions/fa1b2c3d4e5f_appraisal_templates.py` | 223 |
| `app/modules/performance/models.py` (additions) | 143 |
| `app/modules/performance/template_service.py` | 676 |
| `app/modules/performance/template_router.py` | 317 |
| `app/modules/performance/template_schemas.py` | 188 |
| `frontend/src/modules/performance/pages/AppraisalTemplatesPage.tsx` | 322 |
| `frontend/src/modules/performance/pages/MyAppraisalPage.tsx` | 68 |
| `frontend/src/modules/performance/templateApi.ts` | 100 |
| `tests/rules/test_58_appraisal_templates.py` | 307 |
| `tests/rules/test_59_ratings_publish.py` | 70 |

All seven models exist: `AppraisalTemplate`, `AppraisalTemplateSection`,
`AppraisalTemplateReviewerLevel`, `MultiRaterType`, `ReviewRater`,
`RatingBand`, `AppraisalTemplateWeight`. Plus `template_id` on
`performance_cycles`, **nullable**, as required.

Its last commit merges PR #171, `feat/59-performance-ratings-publish` — so
package 59 (ratings, weights calculation, publish endpoint, wizard steps
5–7) is already folded in.

**Do not rebuild any of this.** Rebuilding would duplicate 3,753 lines and
collide with a migration that already exists.

### 1.1 It chains onto main cleanly

The migration's `down_revision` is `f9c4d2e1a3b7`, which **is the current
head on main** (the chat-tables migration). The migration slots straight
on. There is no revision renumbering to do.

### 1.2 What stands between it and main

- The branch is **11 commits behind main, 6 ahead**. Merge base `d1f5426`,
  16 December.
- A dry-run merge reports **5 conflict points**.
- The overlap is the **chat module**. That branch carries chat; chat was
  separately restored onto main in PR #175 with the **same migration
  revision id** `f9c4d2e1a3b7`.

### 1.3 How to resolve the chat conflict

Main's chat is the one that ships — it was fixed after this branch was cut
(PR #176 removed a double `/api/v1` prefix in `chat/api.ts`).

For every conflicting chat file — `app/modules/chat/*`,
`frontend/src/modules/chat/*`,
`alembic/versions/f9c4d2e1a3b7_chat_tables.py`, `tests/rules/test_50_chat.py`
— **take main's version**. Drop the branch's copy entirely.

Keep only the performance work.

---

## 2. What to do

### Commit 1 — bring the work onto a fresh branch

Create `feat/perf-04-appraisal-template` from current `origin/main`, then
bring the six performance commits across. Cherry-pick them, or apply the
performance-only diff — whichever you can do **without**
`git checkout`, `switch`, `restore`, `reset` or `stash`, which are
forbidden on this repo.

Resolve the chat conflicts as section 1.3 says.

**Do not rebase `origin/feat/58-performance-templates` itself.** Leave it
untouched on origin so Neha can compare if anything goes wrong.

State in your reply exactly which commits you carried across and which
files you took from main.

### Commit 2 — verify what you inherited

You did not write this code. Check it rather than trusting it. Report pass
or fail on each, and fix what fails:

1. **RLS on all seven new tables.** The migration contains only **3**
   matches for `ROW LEVEL SECURITY` / `CREATE POLICY`, and there are seven
   tables. Either a helper applies it in a loop, or some tables have no
   policy. **Find out which, and make sure every one of the seven has FORCE
   RLS and a policy.** This is the most important check in this package.
2. `company_id` comes from the verified JWT on every endpoint, never the
   body.
3. The service raises `AppError` subclasses, never `HTTPException`.
4. The service owns the commit; the repository never commits.
5. Another tenant's template returns **404, not 403**.
6. Every weight and score is `Decimal` with explicit `ROUND_HALF_UP`, never
   float.
7. Every new route has a permission-catalogue key and a guard. Name any key
   that was added.
8. `template_id` on `performance_cycles` is nullable with a sensible
   `ondelete`.

### Commit 3 — fill the gaps against the specification

Compare what exists against `PERFORMANCE_SPEC.md` section 2 in the repo
root. These are the gaps already found — check the whole section, there may
be more.

**Missing from step 5 (the "advanced" block):**

- `round_off_score`
- `hide_score_from_appraisee`
- `hide_score_from_multi_raters`
- `hide_score_from_reviewers`
- `include_empty_modules`
- `show_rating_guideline`

Those three `hide_score_from_*` are **independent, per audience**. They
answer "does the employee see who said what". Do not collapse them into one
flag.

**Missing from step 2:**

- `guideline_document_url` on `appraisal_template_sections` — the guideline
  document an admin uploads for the employee.

**Verify, and add if absent:**

- Module **weights total 100**, rejected with the actual total in the
  message.
- **Normalization percentages total 100**, same.
- **Rating bands neither overlap nor leave a gap**, rejected with both band
  names in the message.
- `multi_rater_min <= multi_rater_max`, enforced in the service.
- A template already used by a cycle cannot have its structure changed.

Add these in **one** new migration on top of `fa1b2c3d4e5f`, with RLS for
anything new.

### Commit 4 — the wizard and the permission work

1. **Check `AppraisalTemplatesPage.tsx` against the 7-step wizard.** Steps
   3 and 6 must be **absent from the stepper** — not disabled — when their
   switch is off in step 1. Say whether it does this today.
2. **Validation errors render beside the field**, never at the top of the
   page. A known defect elsewhere in the product (`UI_REBUILD_SPEC.md`,
   B12 item 88) that must not be repeated here.
3. **Permission rendering.** This branch cuts after package 1, so use
   `useCan` and `<Can>` from `frontend/src/app/`. A `view` user sees the
   template read-only with **no Save, no Add step, no Delete** — absent
   from the DOM, not disabled. Add every new route to `ROUTE_ACCESS`.
4. **No duplicate page header** (`UI_REBUILD_SPEC.md` Rule A2).
5. **Template list page**: name, which review types it includes, how many
   cycles use it. The cycle count is **clickable** and opens those cycles
   (Rule A6).

---

## 3. Tests

The branch ships `test_58_appraisal_templates.py` (307 lines) and
`test_59_ratings_publish.py` (70 lines). **Read them first and say what
they already cover.** Add only what is missing:

1. **E3 — the critical one.** An existing cycle with `template_id` null
   behaves exactly as today. Take an existing cycle test, run it unchanged,
   assert the same result. **Name that test in your reply.**
2. Weights totalling 95 rejected, message contains "95".
3. Normalization totalling 105 rejected, message contains "105".
4. Bands 3.1–4.0 and 3.5–4.5 rejected as overlapping, both named.
5. Bands 1.1–2.0 and 3.1–4.0 rejected as leaving a gap.
6. `multi_rater_min` 5 with `max` 3 rejected.
7. Each `hide_score_from_*` flag independently hides the score from that
   audience and from no other.
8. A template from another company returns **404**.
9. **RLS: a direct query as another tenant returns zero rows from every one
   of the seven tables.** Write this even if you believe the policies are
   there.
10. A `view` user cannot create, update or delete; a `configure` user can.
    **No code change between the two — only the grant.**
11. A template in use by a cycle cannot have its structure changed.
12. (Frontend) Step 3 absent from the stepper when multi-rater is off.
13. (Frontend) A validation error renders beside its field.
14. (Frontend) With a `view` grant, Save and Delete are absent from the DOM.
    `queryBy`, not `getBy`.

---

## 4. Out of scope — do not build these here

Specified and coming, but not in this branch:

- The 8-step cycle-run wizard (not yet specified by Neha)
- The Summaries dashboard and its charts
- Manager screens and the multi-rater rating screen
- Feedback questions carrying across managers
- The nine-box screen on `PotentialBand`

`PotentialBand` already exists in the backend with **no frontend caller at
all**. Leave it. Do not assume it is missing because there is no screen.

If you need one of these to finish, stop and say so rather than building
half of it.

---

## 5. What to put in your reply

1. Which commits you carried across, and which files you took from main.
2. **The RLS answer**: how many of the seven tables had a policy before you
   started, and how many have one now.
3. Every item in Commit 2's checklist, with pass or fail.
4. What the two existing test files already covered, so it is clear what
   you added.
5. The existing cycle test you reused for E3, by name.
6. Confirmation that test 10 changed only the grant.
7. The new migration's filename and `down_revision`.
8. Any field in `PERFORMANCE_SPEC.md` section 2 you still could not map to
   a column. Name it. Do not drop it silently.
9. Any skipped test, by name, with the reason.
10. The final line of the preflight run.

---

# STANDING RULES — these override anything above

## S1. Which branch to cut from

This package's branch: **`feat/perf-04-appraisal-template`**

The package before this one is on branch
**`feat/ui-01-permission-rendering`**.

1. Run `git fetch origin` and check whether
   `feat/ui-01-permission-rendering` is merged into `origin/main`:
   `git branch -r --merged origin/main | grep ui-01-permission-rendering`
2. **If it is merged** — cut from `origin/main`. Preferred.
3. **If it is not merged** — cut from `feat/ui-01-permission-rendering`
   instead, and say so in your reply.
4. Never rebase a branch something else is stacked on. If a rebase looks
   necessary, **stop and say so**.

Create the branch without `git checkout`, `switch`, `restore`, `reset` or
`stash`.

## S2. Finish the job — do not stop at the first obstacle

Carry this package through to a **green full suite**, then push.

**Local database problems are yours to fix.** You are authorised to drop
and recreate the test database `ems_pro_test`, run `alembic upgrade head`
on the dev database, and re-stamp a database whose revision disagrees with
its tables. Do not ask permission for these.

**Note for this package specifically:** the dev database already holds the
`feat/58` appraisal-template tables from when that branch was run locally.
Expect a `DuplicateTable` error. Recreate the database rather than working
around it.

**Never authorised:** touching `.env`, printing a secret,
`git checkout` / `switch` / `restore` / `reset` / `stash`, force-push, or
merging.

If a genuine blocker remains after you have tried, say what it is, what you
tried, and what you need. One clear question.

## S3. Push when green

1. `scripts/preflight.sh` once (includes `TZ=UTC venv/bin/pytest -q -rs`).
2. Only when green: `git push -u origin feat/perf-04-appraisal-template`
3. Report the final line and the branch name.
4. **Never merge.** Neha opens and merges.

## S4. What happens next

Nothing — this package runs beside package 2. Neha decides the next one.

## S5. Commit count

Four commits is the shape above. More is fine if the work has more natural
parts — say why. One pull request.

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
