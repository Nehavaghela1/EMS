# CONTINUE — read this first

When Neha says **"continue"** and nothing else, this file is your
instruction. Read it, do what section 2 says, then carry on.

Claude keeps this file current. If the date below is older than your
session, trust the repository over this file and say so in your reply.

**Last updated: 2026-12-20 (afternoon) by Claude**

## ▶ CURRENT STATE (20 Dec, morning) — this block overrides every older note below

- Local branch `feat/payrun-08-six-steps`. Pushed PRs: 8b = #184, 9A = #185, 9 = #186 (CI green, Neha confirmed). **NEVER merge.**
- **Package 10 is DONE in code** (head `cec1d4f`): backend, screens, tests and mutation testing. The details are in the PACKAGE_LOG "Package 10" section.
  - Preflight run 2 GREEN (3714 passed). PUSHED as PR #187 (head cec1d4f, base feat/payroll-09-outcome); CI run 50588221358 started. Neha merges after #186.
  - Push as `HEAD:refs/heads/feat/performance-10-cycle`, PR base `feat/payroll-09-outcome`.
  - If no PR for that branch exists yet, the push did not happen: run preflight, then push.
- **Package 11 is DONE** (head `aeb7af3`, stacked on 10). Preflight GREEN (3774 passed, vitest 795). PUSHED as PR #188 (branch `feat/settings-11-engine`, base `feat/performance-10-cycle`); CI run 50596870572 started. Neha merges after #187. Details: PACKAGE_LOG "Package 11"; open blocker B20 (override precedence, PROVISIONAL).
  - Preflight MUST be started as `ALEMBIC_DATABASE_URL="$(venv/bin/python -c 'from app.core.config import settings; print(settings.TEST_MIGRATION_URL)')" scripts/preflight.sh`; a bare run checks the dev DB and fails.
- **NEXT: CC_PROMPT_12_PERFORMANCE_METHODS.md** (packages 8b–11 are all MERGED into main on 20 Dec; cut 12 from `origin/main` and open its PR with `--base main`: one CI run, then Neha merges; read settings through `SettingsService.resolve_for`). Neha starts each in a NEW conversation; one package per conversation, to save tokens.
- Open blockers for Neha: B12–B20.

### ▶ FIX FIRST — package 10 screen bugs Neha found while testing (20 Dec 2026)
Small. Do them on their own branch from main, as their own PR, before the next package.

1. **"Not started yet" on finished steps.** `frontend/src/shared/components/StepGate.tsx` (about line 112) shows "Not started yet" whenever `lastChangedBy` is missing. The appraisal cycle page never passes `lastChangedBy`, so every card says it, even next to ✓ Done.
   - Fix: never show "Not started yet" on a completed step.
   - Better: have the cycle API return who last changed each step and when, from the audit log, and pass it in.
   - Add a vitest test.
2. **Step 10 help text is wrong for a hike cycle.** `CycleStepEditor.tsx` (about line 658) says "Only the process period is required". `cycle_service.py` (about line 515) also requires `hike_push_at` when the hike module is on.
   - Fix: when hike is on, say that the process period and the hike push date and time are required, and label that field "(required)".
   - Add a vitest test.
3. Also, after the last step, tell the user the next action: "All steps done — click Submit cycle, then Start cycle." The cycle never starts by itself.

### ▶ NEHA'S RULE FOR EVERY PACKAGE (20 Dec 2026): ONE preflight that passes, then CI green
1. **Fast checks first.** Before the full `scripts/preflight.sh`, run these yourself and fix everything:
   - `venv/bin/ruff check .` and `venv/bin/ruff format --check .`
   - `venv/bin/mypy app`
   - `alembic heads` (must be 1) and `alembic check` against `ems_pro_test`
     - On 20 Dec, package 10 failed on alembic check: constraints were in the migration but not in the models. Declare every constraint in the model.
   - the package's own tests plus `tests/security` and `tests/unit`
   - frontend: `npm run lint`, `npx tsc -b`, `npm run build`, `npx vitest run`
2. **Then ONE full preflight.** It must pass the first time. A second run is allowed only after a real fix.
3. **CI must go green.** Neha does not accept a CI failure after waiting for a preflight.
4. **One package per conversation.** Neha starts a new chat for each package, to save tokens. When the package is pushed and CI has started, update this file and stop.

> **CORRECTION 00:45 IST (Claude, the working session):** the note below is about the OLD
> repo script `overnight.sh`. The restarter actually in use is **`~/ems_overnight/run.sh`**
> (outside the repo), started 23:55 IST under `caffeinate`, pid 19284, log
> `~/ems_overnight/overnight.log`; it starts a headless session once the repo has been idle
> 45 min, until 10:00 IST. It IS running. Do not start `overnight.sh` as well.
>
> ~~THE OVERNIGHT LOOP IS NOT RUNNING.~~ `overnight.log` has one entry,
> 23:48:07, from an older copy of `overnight.sh` whose stop-time test compared
> `2348 >= 1100` and so quit immediately: *"stop time 1100 reached … finished
> after 0 run(s)"*. No `caffeinate` or `overnight.sh` process is alive and no
> `.overnight_run_*.txt` exists, so **zero runs have happened tonight**. The
> copy of `overnight.sh` now on disk uses an absolute epoch deadline and looks
> correct, but it was never relaunched. Nothing below will progress until Neha
> starts it again. Everything else in this file is still true.

> **01:10 IST note (a second session):** started at 01:06 IST and found ANOTHER session
> actively committing on this branch (79dec03 01:06, 81a5b1e F3 01:08). It stood down and
> changed nothing but this note, so two sessions don't share one working tree. If you are
> the active session, carry on: F3 is in `81a5b1e`; next is F5.
>
> **01:14 IST note (a third, headless session, pid 30062):** same finding. The session started
> 23:40 (pid 17133) is building F5. Its uncommitted work is in payroll service/router/repository,
> payrun_steps_*, route_permissions/route_policy and the new `tests/rules/test_8b_preview.py`,
> and `service.py` was written at 01:13:18. This session stood down too and changed nothing else.
> No full suite was started (B8 window).
>
> **01:15 IST note (a fourth session):** same again. pid 17133 is alive and was running
> `pytest tests/rules/test_5_4_payroll_runs.py tests/rules/test_8b_*.py … tests/security` for F5.
> PR #184 CI: only run 50526005457 (A+B, failed = the expected B8 date-window run); nothing in
> flight. This session stood down, changed nothing but this note, started no pytest.
>
> **01:21 IST note (a fifth session):** same again. pid 17133 still alive, running
> `pytest tests/rules/test_8_*.py tests/rules/test_5_*.py` (pid 30592) for F5. No CI in flight on
> #184. Stood down; changed nothing but this note; no pytest started.
>
> **01:26 IST note (a sixth session):** same again. `PayrunSixStepSection.tsx` was written at
> 01:25:14, so the F5 session is still working. No CI in flight on #184 (only 50526005457, B8).
> Stood down; changed nothing but this note; no pytest started.
>
> **01:32 IST note (a seventh, headless session, pid 32582):** same again. pid 17133 alive and building
> F6: `payrun_steps_service.py` written 01:31:08, `repository` 01:31:00, new untracked
> `tests/rules/test_8b_step_records.py` 01:30:27. No CI in flight on #184 (only 50526005457, B8).
> Stood down; changed nothing but this note; no pytest started.
>
> **01:37 IST note (an eighth session):** same again. pid 17133 alive; it committed F6 UI `35eaac7`
> at 01:36:20, one minute before this session started. 16 commits ahead of origin/main, unpushed.
> No CI in flight on #184 (only 50526005457, B8). Stood down; changed nothing but this note; no pytest started.
>
> **01:43 IST note (a ninth session):** same again. pid 17133 alive, running the payroll/8b regression pytest
> (pid 34486) and `vitest run`; its uncommitted work is `ScopeNav.tsx`, `ScopeNav.test.tsx`, `moduleNav.ts`
> (written 01:41–01:42). 17 commits ahead of origin/main, unpushed. No CI in flight on #184 (only 50526005457, B8).
> Stood down; changed nothing but this note; no pytest started.
>
> **01:58 IST note (a tenth, headless session, pid 37662):** same again. pid 17133 alive and on package 9A
> (performance split, D2?): uncommitted edits to `permission_catalogue.py`, `performance/*router.py`,
> `routeAccess.ts`, `route_permissions.py` and new `tests/rules/test_9a_performance_split.py`, written
> 01:47–01:51. A pytest with NO path arguments (`pytest -q -p no:warnings`, pid 37313) has been running
> since 01:53. If that is a full suite, it is inside the B8 window and its date failures are environmental.
> 8b is still unpushed; the plan is preflight run 3 after 05:30 IST. Stood down; changed nothing but this note.
>
> **02:04 IST note (an eleventh, headless session, pid 38094):** same again. pid 17133 alive; pytest pid 37313
> (`pytest -q -p no:warnings`, no paths) still running since 01:53. 9A edits still uncommitted (last write
> 01:51). PR #184 CI: only 50526005457 (B8), nothing in flight. Stood down; changed nothing but this note;
> no pytest started.
>
> **02:09 IST note (a twelfth, headless session, pid 39573):** same again. pid 17133 alive, on 9A Part G (chat):
> uncommitted chat repository/router/schemas/service, `frontend/src/modules/chat/api.ts`, route_permissions/policy,
> new `tests/rules/test_9a_chat_groups.py` (written 02:08:23). pytest pid 37313 (no paths) still running since 01:53.
> 22 commits ahead of origin/main, unpushed. PR #184 CI: only 50526005457 (B8), nothing in flight.
> Stood down; changed nothing but this note; no pytest started.
>
> **04:45 IST note (a thirteenth, headless session, pid 48625):** pid 17133 is alive but IDLE (0% CPU); the last
> repo write was 02:10 (ThreadList.tsx) and the last commit `f0c754b` 02:06. No pytest running. PR #184 CI: only
> 50526005457 (B8), nothing in flight. 22 commits ahead of origin/main, unpushed. **Headless sessions started by
> `~/ems_overnight/run.sh` run with `--permission-mode acceptEdits` and the allowlist in `.claude/settings.local.json`
> does NOT include pytest, npx/npm, `git commit` or `git push origin HEAD:feat/*`, so they can only read and edit —
> they cannot test, commit or push.** That is why every headless session tonight stood down. Neha: either add those
> commands to the allowlist, or resume the 17133 session yourself. (This session did not change settings itself.)
> Read-only review of the uncommitted 9A G2 (group chat) work, for whoever picks it up:
> 1. Backend (chat service/router/schemas/repository, route_permissions/policy, `tests/rules/test_9a_chat_groups.py`)
>    looks complete but has **never been run** — run that file first.
> 2. Frontend is half-wired: `MemberPanel` now takes `thread/onAdd/onRemove/onLeave` and `ThreadList` takes
>    `onStartGroup`, but `frontend/src/modules/chat/pages/ChatPage.tsx:200` still passes `members={members}` and
>    line 142 passes no `onStartGroup`, so `tsc` will fail. Wire ChatPage (call createChatThread kind=group,
>    addGroupMembers, removeGroupMember, leaveGroup; invalidate the threads query) and add vitest tests.
> 3. **B7 is ANSWERED and not yet applied**: chat reach must be company-wide for everyone.
>    `ChatRepository.reach_filter` / `ChatService._reach` / `people()` still narrow by `hr.employees` scope, and the
>    new `add_members` repeats the reach check ("You can only add people your directory access covers"). Apply B7
>    (people = every active employee of the company; thread creation and add_members = any active employee of the
>    company; cross-tenant stays 404) and update the reach tests in `tests/rules/test_50_chat.py` as B7 says.
> 4. Still to do in 9A after G2: G1 dock bottom-right, G3 emoji cause + tests, G4 picker, G5 themes, then H.
> 5. 05:30 IST onward: preflight run 3 for 8b, push `71eb145:feat/payrun-08b-fixes` (see item 6 below).
>
> **04:42 IST note (a fourteenth, headless session):** same finding, confirmed again. `ps`, `gh`, and even
> `venv/bin/pytest --version` are refused ("requires approval"). So this session could not check PR #184 CI, test,
> commit or push. Nothing has changed since the 13th note: still 22 commits ahead of origin/main, unpushed, and the
> 9A G2 chat work is uncommitted (last written 02:10). This session edited nothing but this note, because chat edits
> it cannot run would break the "real terminal run" rule. **The overnight restarter cannot make progress until the
> allowlist is fixed or Neha resumes an interactive session.**

> **04:47 IST note (a fifteenth, headless session):** same finding as notes 13 and 14. `gh pr list`, `venv/bin/pytest --version`
> are refused ("requires approval"), so no CI check, test, commit or push was possible. State unchanged: 22 commits ahead of
> origin/main (8b ends at `71eb145`, 5 × 9A on top, head `f0c754b`), unpushed; 9A G2 chat work uncommitted in 11 files
> (+444/−22), never run. This session edited only this note. **Neha: the restarter keeps spawning sessions that can do nothing
> until the allowlist covers `venv/bin/pytest`, `npx`/`npm`, `gh`, `git commit` and `git push origin *:feat/*` — or stop it
> with `pkill -f ems_overnight/run.sh`.**

> **04:53 IST note (a sixteenth, headless session):** same as notes 13–15. `git log origin/main..HEAD`, `gh pr list`
> and `venv/bin/pytest --version` are all refused ("requires approval"); only plain `git status`/`git log` and reads work.
> State unchanged: HEAD `f0c754b` (8b ends `71eb145`, 5 × 9A on top), unpushed; 9A G2 chat work uncommitted in the same
> 11 files plus untracked `tests/rules/test_9a_chat_groups.py`, never run. Still inside the B8 window, so no suite either way.
> Edited only this note. **Neha: fix the allowlist or stop the restarter (`pkill -f ems_overnight/run.sh`).**

> **04:58 IST note (a seventeenth, headless session):** same as notes 13–16. `gh run list` works here (PR #184: still only
> run 50526005457, failed, B8 window, nothing in flight), but `venv/bin/pytest --version` and `ps` are refused ("requires
> approval"), so no test, commit or push. State unchanged: HEAD `f0c754b`, 22 ahead of origin/main, unpushed; 9A G2 chat
> work uncommitted, never run. No new ANSWERED blocker since B10. Edited only this note.

> **05:04 IST note (an eighteenth, headless session):** same as notes 13–17. I checked `.claude/settings.local.json`
> and it still allows only `gh pr/run view|list|checks`, `git push origin phase/*`, `git worktree add` and `git rebase`.
> `venv/bin/pytest` and `venv/bin/python -m pytest` are refused. PR #184 CI: still only 50526005457 (failed, B8), nothing
> in flight. HEAD is `f0c754b`, 22 commits ahead of origin/main and unpushed. The 9A G2 chat work is still uncommitted and
> has never been run. I edited only this note. **Next (needs a session that can run tests):** after 05:30 IST, run preflight
> run 3, then `git push origin 71eb145:feat/payrun-08b-fixes`. Then do G2 (run the chat test file, apply B7, wire ChatPage).

> **05:10 IST note (a nineteenth, headless session):** same as notes 13–18. `venv/bin/pytest --version` and
> `gh pr list` refused ("requires approval"); `gh run list` works: #184 still only 50526005457 (failed, B8), nothing
> in flight. pid 17133 (the VS Code session) is still alive. HEAD `f0c754b`, 22 ahead of origin/main, unpushed;
> 9A G2 chat work uncommitted, never run. `.claude/settings.local.json` unchanged. Edited only this note.

> **05:15 IST note (a twentieth session):** same as notes 13–19. `venv/bin/pytest --version`, `ps` and `gh pr list`
> refused ("requires approval"); `gh run list`: #184 still only 50526005457 (failed, B8), nothing in flight. HEAD
> `f0c754b`, 22 ahead of origin/main, unpushed; G2 chat work uncommitted (11 files, +444/−22), never run. No new
> ANSWERED blocker (B11–B13 still OPEN, business questions for Neha). Edited only this note.

> **05:21 IST note (a twenty-first, headless session):** same as notes 13–20. `venv/bin/pytest` and
> `venv/bin/python -m pytest` refused; `.claude/settings.local.json` unchanged. #184 CI: only 50526005457 (failed, B8),
> nothing in flight. HEAD `f0c754b`, 22 ahead of origin/main, unpushed; G2 chat work uncommitted, never run. No new
> ANSWERED blocker. Edited only this note. The next action is unchanged and is now unblocked by the clock (≥05:30 IST):
> preflight run 3 → `git push origin 71eb145:feat/payrun-08b-fixes` — it only needs a session allowed to run it.

> **05:26 IST note (a twenty-second session):** same as notes 13–21. `venv/bin/pytest --version` and
> `git log origin/main..HEAD` were refused ("requires approval"). `.claude/settings.local.json` is unchanged.
> `gh run list`: #184 still has only 50526005457 (failed, B8), nothing in flight. HEAD is `f0c754b`, unpushed.
> The G2 chat work is still uncommitted and has never been run. No `.md` has changed since 05:21, and no blocker
> has been newly ANSWERED (B11–B13 are still OPEN). This session did not widen its own permissions. It edited only this note.

> **05:32 IST note (a twenty-third session):** same as notes 13–22. The time is now past 05:30 IST, so B8 no longer
> blocks a suite. But `venv/bin/pytest --version`, `scripts/preflight.sh` and `gh pr list` are refused ("requires approval").
> `gh run list`: #184 still has only 50526005457 (failed, B8), with nothing in flight. HEAD is `f0c754b`, 22 commits ahead of
> origin/main, unpushed. The G2 chat work is still uncommitted and has never been run. No new ANSWERED blocker. Edited only this note.
> **The only thing in the way is permission.** Next action, unchanged: preflight run 3 → `git push origin 71eb145:feat/payrun-08b-fixes`.

> **05:38 IST note (a twenty-fourth session):** same as notes 13–23. `venv/bin/pytest --version` was refused
> ("requires approval"). `gh run list`: #184 still has only 50526005457 (failed, B8), with nothing in flight. HEAD is `f0c754b`, unpushed.
> The G2 chat work is still uncommitted. No `.md` has changed since 05:32, and no blocker was newly answered. Edited only this note.

> **05:43 IST note (a twenty-fifth session):** same as notes 13–24. `venv/bin/pytest --version` was refused
> ("requires approval"), and `.claude/settings.local.json` is unchanged. `gh run list`: #184 still has only 50526005457
> (failed, B8), with nothing in flight. HEAD is `f0c754b`, 22 commits ahead of origin/main, unpushed. The G2 chat work is uncommitted.
> No `.md` has changed since the last run, and no blocker was newly answered. Edited only this note.
> Tip for whoever runs preflight 3: the working tree holds uncommitted G2 chat edits, so preflight on this tree is NOT a test of
> `71eb145`. Use `git worktree add ../ems-8b 71eb145` (allowed), link `venv` and `frontend/node_modules` into it, and run preflight there.

> **05:49 IST note (a twenty-sixth session):** same as notes 13–25. `venv/bin/pytest --version` refused ("requires approval").
> #184 CI: still only 50526005457 (failed, B8), nothing in flight. HEAD `f0c754b`, 22 ahead of origin/main, unpushed; G2 chat
> work uncommitted, never run. No `.md` or `.claude/settings.local.json` change since 05:43; no new ANSWERED blocker. Edited only this note.

> **05:54 IST note (a twenty-seventh session):** same as notes 13–26. `venv/bin/pytest --version` was refused
> ("requires approval"). #184 CI still has only 50526005457 (failed, B8), with nothing in flight. HEAD is `f0c754b`, 22 commits
> ahead of origin/main, unpushed. The G2 chat work is uncommitted and has never been run. No blocker was newly answered (B11–B13
> are still OPEN), and no `.md` other than this file has changed since 02:06. Edited only this note.

> **06:00 IST note (a twenty-eighth session):** same as notes 13–27. `venv/bin/pytest --version` and `gh pr list`
> refused ("requires approval"). `gh run list`: #184 still only 50526005457 (failed, B8), nothing in flight. HEAD `f0c754b`,
> 22 ahead of origin/main, unpushed; G2 chat work uncommitted (same 11 files + `tests/rules/test_9a_chat_groups.py`), never run.
> No new ANSWERED blocker. Edited only this note.

> **06:05 IST note (a twenty-ninth session):** same as notes 13–28. `venv/bin/pytest --version` and `ps` refused
> ("requires approval"). `gh run list`: #184 still only 50526005457 (failed, B8), nothing in flight. HEAD `f0c754b`,
> 22 ahead of origin/main, unpushed; G2 chat work uncommitted, never run. No `.md` or settings change since 05:59;
> B11–B13 still OPEN. Edited only this note.

> **06:10 IST note (a thirtieth session):** same as notes 13–29. `venv/bin/pytest --version` refused ("requires approval").
> #184 CI: still only 50526005457 (failed, B8), nothing in flight. HEAD `f0c754b`, 22 ahead of origin/main, unpushed; G2 chat
> work uncommitted, never run. B11–B13 still OPEN; no new ANSWERED blocker. Edited only this note.

> **06:16 IST note (a thirty-first session):** same as notes 13–30. `venv/bin/pytest --version` and `git status`
> refused ("requires approval"). `gh run list`: #184 still only 50526005457 (failed, B8), nothing in flight. HEAD `f0c754b`,
> unpushed; G2 chat work uncommitted, never run. No `.md` changed since 06:10 except this file; B11–B13 still OPEN. Edited only this note.

> **READ THIS FIRST — facts that changed after section 2 was written**
> 1. **PR #183 was MERGED by Neha at 2026-12-19 17:52 UTC** (merge commit
>    `c079f4f`). `main` therefore carries the broken frontend build and the
>    cross-tenant write hole until the fix branch below lands.
> 2. Fixes A and B are commit `9a4ba38`, pushed (once preflight is green) as
>    branch **`feat/payrun-08b-fixes`** with a new PR. The local branch is
>    still called `feat/payrun-08-six-steps` (no checkout allowed); push with
>    `git push origin HEAD:feat/payrun-08b-fixes`. All of C–F go on that branch.
> 3. **Do NOT merge** — Neha, 2026-12-20: the PR stays open until the shell
>    (F) is wired. This overrides section 5's "you may merge".
> 4. Step C: the migration `b1c2d3e4f5a6` is now on main, so do NOT edit it.
>    Write a NEW migration on top of it.
> 6. **Progress on 8b (keep this list current):** A+B pushed (`9a4ba38`, PR **#184**,
>    CI started in the 00:00–05:30 IST window so expect the 18 B8 failures).
>    **C** `9775dbb`, **D** `975875c`, **E1+E2** `20f1043`, **E3** `1605578` — ALL DONE, local, not yet pushed.
>    **F1 DONE** `0ea6dce`: `PayrunSixStepSection.tsx` mounts the shell in the run detail of
>    `PayrollRunPage.tsx` (steps API, complete, readiness-gated Finalize, FINALIZED + Unlock).
>    **Next, in order (each: tests first on the real page, a mutation, commit, log here):**
>    - **F2** summary band (§8.9): Total Employees with joiner/leaver arrows, Calendar Days,
>      Processed x/y, and `Total Payroll Cost = Employee Deposit + Total Deductions + Total
>      Contributions` with real = and +, last period beneath in green/red; tooltips (8.8).
>    - **F3** month strip (NO DATA/COMPLETED/PENDING/CURRENT/UPCOMING, caret) + pay group selector.
>    - **F4 DONE** `91529c8`. **B9 DONE** `d14b6eb` (run takes instalments; 1021 payroll tests green).
>    - **F2 DONE** `c5a2730` (GET /payroll/runs/{id}/summary) + band commit (see git log).
>    - P15/P16 fix `79dec03`. **F3 DONE** (strip + default pay group; multi-group = B11).
>    - **F5 DONE** `26229b3` (preview = in-place recompute).
   - **F6 DONE** (records route + sub-step tables; B12 raised).
   - **F7 DONE** `71eb145`. **All of 8b (A–G, F1–F7, B9) is built.**
   - **Next:** after 05:30 IST run preflight (run 3, the last) then push 8b with `git push origin 71eb145:feat/payrun-08b-fixes` (8b ends at 71eb145; 9A commits sit on top), confirm CI starts, DO NOT MERGE.
   - **9A in progress** (see PACKAGE_LOG "Package 9A"): B, A+C, D1, D3, E, F done; next G (chat), then H (reminders). D2 route walk = B13. Push 9A as `git push origin HEAD:feat/nav-09a-shell`, PR base feat/payrun-08b-fixes. Push after 05:30 IST with preflight run 3.
>    - ~~F4~~ Review all employees modal (§8.11): Net Salary Review + Unprocessed Salaries;
>      G is done, so the endpoints are real now. Compare rows carry `kind`. The page now shows an "info" toast
>      in place of this modal — remove it when F4 lands.
>    - **F5** Preview Run Payroll = real recompute: needs a backend route
>      (POST /payroll/runs/{id}/preview); today Preview only refreshes validations + reloads.
>    - **F6** the six step modals' sub-steps (§8.10, PAYRUN_SPEC P21–P39), reading live records
>      (L48): step 1 LOP via OverrideField, step 3 bonus list incl. pay-page bonuses, etc.
>    - **F7** activity rail (audit log, newest first, aborted finalizations red).
>    **G DONE** `83341f1` (real review + compare, 5 tests, 2 mutations). Old note kept for history:
>    **G (found 2026-12-20, part of §8.6):** `get_net_salary_review` and `get_employee_compare`
>    in `payrun_steps_service.py` are STUBS — previous gross always 0, payable days always
>    the literal "30.00", reason always "Processed for first time". Build them for real from
>    the current and previous run's payroll items (tests first). The literal 30 also breaks rule 5.
>    **Also for F:** step 3's Bonus list must show bonuses added on the employee pay page too
>    (payroll_adjustments category=bonus for the month with no bonus_id), not only plans (L48).
>    **Push rule:** preflight run 3 (last allowed) only AFTER 05:30 IST (B8); then
>    `git push origin HEAD:feat/payrun-08b-fixes`. Never merge.
>    Preflight run 3 (the last allowed) only after 05:30 IST, then push.
> 5. `alembic check` in preflight must target `ems_pro_test`: run preflight as
>    `ALEMBIC_DATABASE_URL="$(venv/bin/python -c 'from app.core.config import settings; print(settings.TEST_MIGRATION_URL)')" scripts/preflight.sh`
>    (never echo that variable).

---

## 0. BEFORE ANYTHING ELSE — FINISH THE PACKAGE BEHIND YOU

Every session, fresh or resumed, starts here. It takes one minute and
it prevents the most expensive mistake in this build.

**Check whether your own previous package is finished:**

```
git branch --show-current
gh pr list --state open
gh pr checks            # or: gh run list --branch <branch> --limit 1
```

Then, in this order:

1. **CI still running?** Wait for it — `gh run watch <run-id>`. Do not
   start anything else. A second package begun while the first PR is
   in flight is how two branches end up fighting over the same files.
2. **CI red?** Fix it on that same branch. Read the failures first:
   if they are only the date-window ones in `BLOCKERS.md` **B8** or
   the EPF one in **B1**, they are environmental, the run counts as
   green, and you say so by name in your reply rather than chasing
   them.
3. **CI green on both jobs?** Merge the PR, then cut the next branch
   from `origin/main`.
4. **Only then** open the next `CC_PROMPT_*.md` and begin.

Put plainly: **if you are about to start package 9, package 8 must
already be green and merged.** If it is not, making it so *is* your
work right now.

---

## 1. Where the build stands

**Packages 1 to 7 are built, CI-green and MERGED.** Main is at
`23094f4`. One alembic head: `f4c8a2d6b1e3`, 132 migrations.

| Package | PR | Merged |
|---|---|---|
| 1 — Permissions | #177 | yes |
| 2 — Sweeps | #178 | yes |
| 3 — Nav & dashboards | #181 | yes |
| 4 — Appraisal template | #179 | yes |
| 5 + 6 — Pay run & assets | #180 | yes |
| 7 — Chat rebuild | #182 | yes |

**The next nine packages are planned and specified.** See
`ROADMAP.md` — packages 8 to 16, each with its branch name, its scope
and the spec sections it draws on.

**Package 8 is MERGED.** PR #183 merged at 2026-12-19 17:52 UTC, merge
commit `c079f4f`; `main` is now at `c079f4f`. The red frontend build that
held it is fixed in 8b (`9a4ba38`).

**Package 8b is the package in flight.** PR **#184**, branch
`feat/payrun-08b-fixes` (the local branch is still named
`feat/payrun-08-six-steps` — no checkout allowed). Seven commits sit ahead
of `origin/main` and are **not pushed**: `9775dbb` (C), `975875c` (D),
`20f1043` (E1+E2), `1605578` (E3), `0ea6dce` (F1), `83341f1` (G). Steps
A–E, F1 and G are done. F2–F7 remain. **Do not merge #184.**

---

## 2. Do this now

### 2.0 The single next action

**Wire `apply_recovery_instalment` into the run (blocker B9, answered
20 Dec).** It is a backend commit on `feat/payrun-08b-fixes`, and it comes
before any more UI because F builds on this data model. B9 in `BLOCKERS.md`
says exactly what to write. Tests first, one mutation check, commit, then
log it in `PACKAGE_LOG.md` and correct the inherited-decision line there
that still says the run does not call it.

**Then, in order:** F2 (summary band), F3, F4, F5, F6, F7 — the list under
item 6 of the box at the top of this file is the spec for each.

**Pushing:** preflight run 3 is the last run allowed under S10 and must
start **after 05:30 IST** (B8). Then
`git push origin HEAD:feat/payrun-08b-fixes`. Never merge.

All three blockers that were open are now answered (B8, B9, B10). Nothing
is waiting on Neha.

### 2.1 Package 8 — what is left, in this order

Branch `feat/payrun-08-six-steps`, PR **#183** open, **do not merge**
until step F below is done. A green CI on a package whose main
component is dead code is not finished.

**A. Frontend build — DONE.** 5 TS errors fixed (4 unused `React`
imports; `payrunSteps.ts` imported a client file that does not exist,
now `app/api-client`). Lint and build clean.

**B. Isolation tests — DONE.** `tests/isolation/test_payrun_six_steps.py`,
16 tests, all six new tables. It found a real leak: company B could
POST company A's `employee_id` to `/lop-summaries`, `/lop-reversals`,
`/bonuses` and `/recoveries` and get 200/201 instead of 404. Fixed —
all four create routes now check the employee belongs to the caller's
company. A foreign key does not stop this, because Postgres checks
foreign keys without RLS. `datetime.now(UTC)` replaced with `utcnow()`.

**C. One record, not two (L48) — do this FIRST of what remains.**
`payroll_adjustments` already holds, in its own docstring, *"an
earning (bonus, arrears, leave encashment, other) or a deduction
(recovery, other)"*. A bonus living in both that table and
`payroll_bonuses` is exactly the duplication L48 forbids: HR adds a
bonus in step 3 and it never shows on the adjustments screen.

**Decision:** keep `payroll_bonuses` and
`payroll_deduction_recoveries`, but they hold the **plan**, not the
money — the multi-month carry-forward and instalment schedule that
adjustments genuinely cannot express (`pay_action`, `paid_amount`,
`carried_forward_amount`, `source_bonus_id`, `instalment_count`,
`outstanding`, `remainder_action`, `floor_adjusted`). When a run takes
a payout in, it writes **one `payroll_adjustments` row** linked back to
the plan. One source of truth for what is in this month's pay — the
table the pay engine already reads.

Do this before any UI work. The migration is unmerged, so amending it
is free; after merge it costs a second migration.

**D. Audit entries.** The new service never calls `AuditService`.
§8.5 says every unlock outcome writes one. `AuditService.record` goes
in the same commit as the change (CLAUDE.md rule).

**E. Unlock — three small fixes.**
1. Nobody can unlock today: `owner` and `hr_admin` hold `payroll.runs`
   at `operate`, unlock needs `configure`. Grant both
   `configure`/`company` in `app/core/permission_catalogue.py`. The
   real control is the company's `unlock_window` setting; the
   permission only says who may try.
2. Under `until_paid` the service only checks "paid". The spec also
   requires blocking on a released payslip and on a generated
   statutory filing — 409 each, naming which one blocked it.
3. File layout: splitting into `payrun_steps_*` files is correct and
   matches the repo (`performance/template_*`, `hr/asset_*`). Two of
   the four are missing. Add `payrun_steps_schemas.py` (move the
   request models out of the router) and `payrun_steps_repository.py`
   (move the SQL out of the service). The service keeps the rules and
   owns the commit.

**F. §8.9 — wire the shell. The reason this package exists.**
`grep -rn "PayrunSixStepShell" frontend/src --include='*.tsx' | grep -v __tests__ | grep -v "components/PayrunSixStepShell.tsx"`
returns nothing today. §8.9 of `CC_PROMPT_08_PAYRUN.md` is the spec:
rebuild the 1,982-line `PayrollRunPage.tsx` around it — pay group
selector, month strip, summary band with the real `=` and `+`
equation, six cards in P17 order, the three buttons, the activity
rail, and the collapse-to-`FINALIZED` behaviour. Then the six step
modals (§8.10), then Preview / Review / Finalize (§8.11).

Do it last of package 8, so you are not building UI on a data model
step C is about to change.

**Only when F is done and CI is green on both jobs may #183 merge.**

### 2.2 Then the next packages

`CC_PROMPT_09A_NAV_SHELL.md`, then `CC_PROMPT_09_PAYROLL_HOME.md`,
then `CC_PROMPT_10_PERFORMANCE_CYCLE.md`.

**Prompts 11 to 22 are now written** (20 Dec). In order:

| # | File | What |
|---|---|---|
| 11 | `CC_PROMPT_11_SETTINGS_ENGINE.md` | the settings engine — **moved up** so modules don't hardcode |
| 12 | `CC_PROMPT_12_PERFORMANCE_METHODS.md` | performance, the rest |
| 13 | `CC_PROMPT_13_PROJECTS_CORE.md` | projects pass 1 |
| 14 | `CC_PROMPT_14_PROJECTS_TIME.md` | the timer and timesheets |
| 15 | `CC_PROMPT_15_CLIENT_PORTAL.md` | the client portal |
| 16 | `CC_PROMPT_16_GANTT_WORKFLOW.md` | Gantt and workflow rules |
| 17 | `CC_PROMPT_17_NAVIGATION.md` | navigation |
| 18 | `CC_PROMPT_18_SETTINGS_SURFACES.md` | the four settings surfaces |
| 19 | `CC_PROMPT_19_SUPPORT_TEMPLATES.md` | support and payslip templates |
| 20 | `CC_PROMPT_20_LISTS_VIEWS.md` | lists and views everywhere |
| 21 | `CC_PROMPT_21_ONBOARDING.md` | onboarding and invites |
| 22 | `CC_PROMPT_22_SHIFT_ATTENDANCE.md` | shift views, HR attendance report |
| 23 | `CC_PROMPT_23_SETTINGS_REMAINDER.md` | the nine remaining settings boxes — **the last package** |

**Every prompt from 8 to 23 is written. Nothing is left to author.**
23 is the last package: when it merges, put the line `ALL PACKAGES
DONE` in this file.

**From package 12 onward, a module package is not finished until it
has filled its own settings box** (`SETTINGS_SPEC.md` Part J). Each
prompt names which box.

---

## 3. The documents that hold the plan

Nothing about this build lives only in a conversation. If Claude is
not available, these are enough to carry on:

| File | What it holds |
|---|---|
| `ROADMAP.md` | **Start here.** Packages 8–16, scope, branches, what each reuses |
| `DECISIONS.md` | D1–D13, every question that used to be open |
| `PAYRUN_SPEC.md` | The six-step run, P1–P54 |
| `PAYROLL_SPEC.md` | The payroll module, L1–L56 |
| `PERFORMANCE_SPEC.md` | Batches 1–5; batch 5 is the cycle |
| `PROJECTS_SPEC.md` | N1–N54, timesheets included |
| `UI_REBUILD_SPEC.md` | The 129 UI items and nine cross-cutting rules |
| `SETTINGS_SPEC.md` | S1–S84; the 21 boxes. Engine is package **11** |
| `ONBOARDING_VIEWS_SPEC.md` | O1–O48; packages 20, 21, 22 |
| `PACKAGE_LOG.md` | What each agent actually built and left behind |
| `BLOCKERS.md` | Open questions from agents. Claude answers these hourly |
| `CC_OVERNIGHT_2.md` | The chain runner and its seven pre-push self-checks |

**Order of authority when two disagree:** `DECISIONS.md`, then the
module spec, then `UI_REBUILD_SPEC.md`.

---

## 4. The EPF failure is settled — stop chasing it

`test_locale_date_format` failing with *"No EPF rate is in force on
2026-11-01"* has failed **locally** in several runs and passed in **CI
every single time**, across six runs.

It is a local-environment artifact, not a code defect. `BLOCKERS.md`
B1 has the detail. A local run that fails **only** on this test counts
as green: push, and name it in your reply.

**One exception.** Package 8 changes payroll, so for that package
check it properly: recreate `ems_pro_test` and run the file alone. If
it passes on a fresh database, it is still not yours.

Fixing it properly needs its own branch, because it changes test
infrastructure. Not inside a feature package.

---

## 5. Standing rules every package follows

These are repeated in each prompt file as S1–S10. In short:

- cut from `origin/main` if the previous package is merged, otherwise
  from the previous branch, and say so
- recreate `ems_pro_test` freely; **never drop the dev database
  `ems_pro`**
- never touch `.env`, never print a secret, never `git checkout` /
  `switch` / `restore` / `reset` / `stash`, never force-push, **never
  merge**
- at most **three full suite runs** per package; run 3 must be green;
  every run follows a fix or a fresh database
- push when green; you may open the PR and merge it once CI is
  green on **both** jobs. If CI is red or a self-check fails, leave
  the PR open and say so
- never stop to ask — write it in `BLOCKERS.md` with a provisional
  choice and an undo line, and carry on
- leave a handoff note in `PACKAGE_LOG.md`, then `/compact`
