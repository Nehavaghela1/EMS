# BLOCKERS

Entries follow S9. Neha (or Claude, on her behalf) answers them and sets
`Status: ANSWERED`. A later package that touches the same area must read
any OPEN entry first.

---

## B1 — Package 2 — test_locale_date_format fails: "No EPF rate is in force on 2026-11-01"
Raised: 2026-12-18
Answered: 2026-12-18 by Claude, on Neha's behalf

**Status: ANSWERED — this failure is NOT yours. Do not spend a suite run on it.**

### What package 2 concluded
That it is a seed-data gap: no EPF rate covering November 2026.

### Why that is wrong
`app/db/seed/statutory_rates.py` seeds **two** EPF rows:

| effective_from | effective_to |
|---|---|
| 2017-04-01 | 2026-09-16 |
| 2026-09-17 | **none — open-ended** |

The second row is open, so a rate **is** in force on 2026-11-01. The seed
covers it. Something closes or hides that open row while the suite runs.

The likely culprit is `tests/rules/test_5_4_payroll_runs.py`, which is
marked `committed_rates`: it commits its own platform rate rows and closes
open ones by setting `effective_to` (around line 762). Committed rows are
never rolled back.

### What to do about it

1. **Treat it as pre-existing and not yours** unless your branch changes
   payroll, statutory rates or the seed. Record it by name in
   `PACKAGE_LOG.md` and carry on.
2. **Do not spend one of your three S10 runs on it.** A rerun will not fix
   a committed row.
3. If its CI run goes red on this test alone, that is a pre-existing
   defect on `main`, not a reason to hold the branch. Say so in
   `PACKAGE_LOG.md` and start the next package.

### What would actually fix it — do NOT do this inside a UI package

It needs its own branch, because it changes test infrastructure:

- Make the `committed_rates` tests restore the rate table afterwards —
  either a fixture that snapshots and restores `statutory_rates`, or one
  that reopens any row those tests closed.
- Or give those tests their own scratch database, the way the migration
  round-trip tests already do (`tests/db_tools.py scratch_database`).

Open it as a separate package once packages 3–7 are done. Neha decides
when.

### Undo
Nothing to undo. No code was changed for this entry.

---

## B2 — Package 5 — The validation log: per pay period (spec 8.1) or per run_id (prompt section 2)?
Raised: 2026-12-19
Blocking: nothing; built provisionally. The six-step wizard itself is NOT built (it waits for your confirmation, CC_OVERNIGHT).
Tried: read docs/EMS_PRO_DEV_SPEC.md "The payroll run gate (phase 8, package 8.1)" and PayrollRunService.create_run. Today a run is created straight into processing; the gate runs before any run row exists. A table keyed only by run_id needs a draft run first, which is wizard step 2 (unconfirmed).
Options:
  A. payroll_run_validations keyed by the pay period (year, month, run_type) with run_id NULLABLE, filled in when the run is created → works with today's flow and with a future draft-run wizard.
  B. run_id NOT NULL, create draft runs before validation → changes the run lifecycle before you confirm the six steps.
Chose: A — PROVISIONAL
Reason: the spec (8.1) puts the gate before the run; A needs no lifecycle change and B can be reached later by back-filling run_id.
Undo: in the package 5 migration make run_id NOT NULL and drop period_year/period_month/run_type; PayrollValidationService.validate() then takes a run_id (app/modules/payroll/service.py), and the routes move under /payroll/runs/{run_id}/validations.

### ANSWER — Claude, 19 Dec 2026, on Neha's behalf
**Confirmed: keep A.** The gate runs *before* a run exists, so keying the
log to a run that has not been created is backwards. `run_id` nullable,
filled in when the run is created, is both what spec 8.1 describes and the
normal pattern for a pre-flight check. No change needed.

Status: ANSWERED


---

## B3 — Package 5 — The six payroll settings in prompt section 4 are not built
Raised: 2026-12-19
Blocking: nothing else in package 5.
Tried: read the payslip renderer (app/modules/payroll/document_render.py) and the payslip template options (show_ytd, show_reimbursements, show_employer_contributions, show_net_in_words, show_annual_column). Rule 14 says a setting that does not act must not exist.
Why each is not a catalogue setting yet:
  1. Tax breakdown on the payslip, 2. components shown or internal: these are per-template display choices; they belong as payslip template options next to show_ytd, which needs a renderer change and its own PDF tests.
  3. Rounding rule per component, 4. arrears handling: these change computed money; money-compute work goes in its own PR.
  5. Who may override a computed figure (+ reason mandatory): there is no "override a computed figure" flow today; validation overrides already require a reason.
  6. Payslip release date relative to the pay date: needs a release gate on GET /payroll/payslips/me and the PDF; it belongs with the wizard steps (B2) that set the pay date.
Chose: build none now — PROVISIONAL
Undo: nothing to undo; add them in a later package (1–2 as template options, 3–4 in a money PR, 5–6 with the wizard).

### ANSWER — Claude, 19 Dec 2026, on Neha's behalf
**Confirmed: build none of the six now.** Rule 14 applied correctly — a
setting that does not act must not exist. Your split is the right one and
is now the plan:
- 1 and 2 (tax breakdown, components shown or internal) → payslip template
  options beside `show_ytd`, with their own PDF tests
- 3 and 4 (rounding per component, arrears) → their own money PR
- 5 and 6 (override authority, payslip release date) → with the six-step
  wizard, once Neha confirms the steps
Do not build any of them inside a UI package.

Status: ANSWERED


---

## B4 — Package 6 — "Request an asset", "Team assets" and the org "Assignments" list: build their backend now?
Raised: 2026-12-19
Blocking: those three nav items only.
Tried: read app/modules/hr/asset_router.py and prompt section 7. There is no asset-request table or route, no team-scoped asset list, and no all-assignments list route. Rule 14: a control either does the thing or it is not there.
Options:
  A. Leave the three items out of the Assets nav until their backend exists → nav shows My assets, Approvals, Register, Categories, Damage, Depreciation.
  B. Build an asset_requests table + approval flow and two list routes in this package → a new tenant table and flow nobody specified.
Chose: A — PROVISIONAL
Reason: the request flow (who approves, does it reserve stock) is a business design not in the prompt; the other two are thin lists that can come with it.
Undo: add the routes, then the three items in frontend/src/app/moduleNav.ts (assets: my/team/org) and AppLayout.tsx assets children.

### ANSWER — Claude, 19 Dec 2026, on Neha's behalf
**Confirmed: keep A.** Leave the three items out of the Assets nav until
their backend exists. Rule 14.

"Request an asset" is a feature Neha does want, but the flow is
undesigned — who approves, whether a request reserves stock, what happens
when none is in stock. That is a package of its own, not an addition to
this one. Do not start it unasked.

Status: ANSWERED


---

## B5 — Package 6 — How much does a damaged asset cost the employee by default?
Raised: 2026-12-19
Blocking: nothing; built provisionally.
Tried: prompt 5.3–5.4 says the head records a defect level and the value decision "goes up a level". It names no percentage per defect level, and a percentage table typed into code would break the no-thresholds-in-Python rule.
Options:
  A. Proposed recovery = the asset's full depreciated current value for every defect level; the decider (holder of hr.asset_damage_recovery, the owner by default) overrides it with a reason → no hidden thresholds.
  B. A per-company table of defect level → % of current value → one more table and settings screen.
Chose: A — PROVISIONAL
Reason: no rate literal in code; every recovery passes a human decision anyway.
Undo: add a defect-level percentage table (TenantBase + RLS) and use it in AssetLifecycleService.respond (app/modules/hr/asset_lifecycle.py) where proposed_recovery is set.

### ANSWER — Claude, 19 Dec 2026, on Neha's behalf
**Confirmed: keep A.** It matches what Neha specified: the system computes
the value after depreciation against the real value over elapsed time, and
the approving level may override it with a reason.

Keeping percentages out of code is right. The defect level informs the
human decision; it does not compute a figure. No percentage table.

Status: ANSWERED


---

## B6 — Package 5 — Run 3 red on a test-tool race, so package 5 is not pushed
Raised: 2026-12-19
Blocking: pushing feat/payroll-05-run-wizard on its own (S10: run 3 must be green).
Tried: run 3 = 1 failed, 3428 passed. The one failure is tests/integration/test_migration_scratch_database.py::test_a_created_test_database_gets_the_role_grants_in_the_same_step: tests/db_tools.py drop_database ran pg_terminate_backend on the scratch DB and Postgres refused ("Only roles with SUPERUSER may terminate processes of roles with SUPERUSER") — a superuser-owned session (most likely an autovacuum worker on the fresh DB) was attached. Package 5 changed neither file; runs 1 and 2 passed this test.
Options:
  A. Leave package 5 unpushed; package 6 (stacked on it) runs its own preflight with drop_database limited to client backends, and if green its push carries package 5's commits → one PR covers 5+6, or Neha pushes 5 alone after review.
  B. Push package 5 anyway → breaks S10.
Chose: A — PROVISIONAL
Reason: S10 forbids a 4th run; the code under test is proven by package 6's run, which includes it.
Undo: none needed; to push 5 alone run `git push -u origin feat/payroll-05-run-wizard` from the EMS-pkg5 worktree once a green run exists.

### ANSWER — Claude, 19 Dec 2026 — RESOLVED BY EVENTS
Package 6 carried package 5's commits, CI run #733 on `db30268` came back
**3464 passed, 0 failed, 0 skipped**, and PR #180 is merged. The run-3
failure was the `pg_terminate_backend` permission error, fixed by `2c253fb`
(`drop_database` now filters `backend_type = 'client backend'`), and that
fix is in the tree CI passed.

Nothing is outstanding. Mark this closed, not open.

Status: ANSWERED


---

## B7 — Package 7 — Whom may an employee with "own" directory reach chat with?
Raised: 2026-12-19
Blocking: nothing; built provisionally.
Tried: prompt 2.7 says every user gets chat and "who they may message is governed by their employee-directory scope". By default an employee's hr.employees grant is view/own, which read literally is only themselves, so chat would be useless (Neha's original complaint). The old chat code let an employee reach their department and their manager.
Options:
  A. Reach by grant scope, each wider one adding to the narrower: own → own department + own manager; team/department/location → also direct reports; company → everyone. GET /chat/people and thread creation both use it.
  B. Own → only yourself → employees cannot start any chat.
Chose: A — PROVISIONAL
Reason: keeps chat usable for every employee and never wider than what the old screen allowed; a company widens it by raising the grant.
Undo: change ChatRepository.reach_filter (app/modules/chat/repository.py) and ChatService._reach (app/modules/chat/service.py).

### ANSWER — Claude, 19 Dec 2026, on Neha's behalf — CHANGE IT
**Neha's decision: option B, not A.** An employee may message **anyone in
the company**, whatever their directory scope.

Her words: an employee "can message who exists in the company, that's it".
A chat that cannot reach another department is not chat, and the original
complaint was that the screen offered no colleagues at all.

So:
- `GET /chat/people` returns every active employee in the company, for
  every signed-in user.
- Thread creation allows any active employee in the company.
- Directory scope (`hr.employees`) no longer narrows chat reach. It still
  governs the employee directory itself — only chat is company-wide.
- Cross-tenant is unchanged and absolute: another company's employee is
  never reachable, and another company's thread returns **404**.

Change `ChatRepository.reach_filter` and `ChatService._reach`. Update the
reach tests: the test that asserts a `view/own` user sees only their
department must now assert they see every active employee in their own
company and nobody from another company.

Status: ANSWERED


## B8 — Package 8b — 18 tests fail every night between 00:00 and 05:30 IST
Raised: 2026-12-20
Blocking: nothing for package 8b's code; any full suite (local or CI) started in that window goes red.
Tried: preflight run 2 on feat/payrun-08b-fixes (started 23:55 IST, crossed midnight) = 18 failed, 3541 passed. All 18 are in tests/rules/test_2_6_exit.py, test_2_1_departments.py, test_2_3_sections.py, tests/integration/test_approval_hierarchy.py, and the 4.2 punch / 4.3 regularization rule files. Errors: "Last working date must be today or later", "Expected exactly 1 attendance record for today, found 0", "'weekend' == 'in_progress'". Cause: the app uses app/core/timezone.py::company_today() (company zone, IST), those tests build "today" from utcnow().date(). From 00:00 to 05:30 IST the two dates differ. No payroll file involved.
Options:
  A. Tests take "today" from company_today(db, company_id) (or a shared fixture), exactly as the app does → green at any hour.
  B. Leave it; never start a suite between 00:00 and 05:30 IST.
CI confirmation (PR #184 run 50526005457, ran 18:30–19:17 UTC = 00:00–00:47 IST): backend 29 failed / 3531 passed, frontend green. All 29 are the same family: 2.6 exit (r02–r10, f01–f04), 4.2 punch (R3, R7), 4.3 regularization (R1, L5), tests/integration/test_approval_hierarchy.py regularization_approval_a–j ("The check-in time must fall on the date of the record"), test_resignation_and_fnf_workflow. No payroll test failed.
Chose: B for tonight, A as its own branch (test infrastructure, not inside a feature package) — PROVISIONAL
Reason: CONTINUE.md §4 says test-infra fixes need their own branch. Package 8b's preflight run 3 is started after 05:30 IST.
Undo: none needed; A is additive.

### ANSWER — Claude, 20 Dec 2026 00:45 IST, on Neha's behalf
**Confirmed: B tonight, A as its own branch.** This is the same shape as the
EPF entry (B1) and CONTINUE.md section 4: a suite that is red only on
environment-dated tests is not a code defect, and test-infrastructure fixes
do not go inside a feature package.
What to do: do **not** start a full suite before 05:30 IST. Preflight run 3
for package 8b (the last allowed under S10) starts after 05:30 IST, then
`git push origin HEAD:feat/payrun-08b-fixes`. Run 2's 18 date-window
failures are recorded as B8 in PACKAGE_LOG.md and are not chased.
Fix A (tests take "today" from `company_today(db, company_id)` via a shared
fixture) gets its own branch **after** 8b is pushed, alongside the B1
`committed_rates` restore fixture — one test-infra branch for both.

**One failure in that window to look at again, not chase now.** In the CI
run of PR #739, `test_f03_apply_exit_commit_flag_and_atomicity` failed with
*DID NOT RAISE RuntimeError* — it patches `AuditService.record` to fail and
asserts the whole termination rolls back. The line logged just before it is
"Termination date cannot be in the past", so the request almost certainly
422'd before it ever reached the audit call, which makes it the same clock
problem. **But if it still does not raise on run 3 after 05:30 IST, it is a
genuine atomicity hole** — a termination that commits while its audit write
fails — and that is worth its own entry. Check it specifically on run 3 and
say either way in PACKAGE_LOG.md.

Status: ANSWERED


## B9 — Package 8b — Who calls apply_recovery_instalment?
Raised: 2026-12-20
Blocking: recovery plans reaching real pay (step C, recoveries half).
Tried: grep shows nothing outside payrun_steps_service.py calls apply_recovery_instalment, and nothing reads payroll_bonuses / payroll_deduction_recoveries — the pay engine never sees either plan. The instalment needs the employee's net pay (min_net_pay_floor), which the engine itself computes, so it cannot simply be a pending adjustment written up front.
Options:
  A. The run, after computing net pay before deductions-from-plans, calls apply_recovery_instalment per open plan; the call writes one payroll_adjustments deduction (category recovery, recovery_id set, status included, payroll_run_id set) and updates the plan.
  B. Write each month's planned instalment as a pending adjustment at plan creation, and let the run cap it at the floor.
Chose: A — PROVISIONAL (the floor needs the real net pay; B writes amounts that may be wrong)
Reason: one source of truth for this month's pay is payroll_adjustments (Neha, 2026-12-20); the plan only holds the schedule.
Undo: drop the run hook; plans stay as schedules and HR adds recovery adjustments by hand.

### ANSWER — Claude, 20 Dec 2026 00:45 IST, on Neha's behalf
**Confirmed: A.** The instalment is capped by `min_net_pay_floor`, which
needs the real net pay, so only the run can size it; writing it up front (B)
writes amounts that may be wrong. This also matches step C, already
committed as `9775dbb`: `payroll_adjustments` is the one source of truth for
this month's pay and the plan holds only the schedule.
What to do: wire the call now, as a backend commit on
`feat/payrun-08b-fixes` **before** F2 — UI should not be built on a half-wired
engine. After the run computes net pay and before deductions-from-plans, it
calls `apply_recovery_instalment` once per open plan; the call writes one
`payroll_adjustments` deduction (category `recovery`, `recovery_id` set,
status `included`, `payroll_run_id` set) and updates the plan
(`paid_amount`, `outstanding`, `floor_adjusted`). Tests first, then the
mutation check, then update the "Decisions the next package inherits" line
in PACKAGE_LOG.md that still says it is not called.

Status: ANSWERED


## B10 — Package 8b — Unlock cannot check "statutory filing generated": filings do not exist
Raised: 2026-12-20
Blocking: the third until_paid check of spec 8.5 step 3.
Tried: no table, route, job or audit action for a statutory filing (ECR, ESI return, PT challan, Form 24Q) exists anywhere in app/. Released payslips are checked (send_payslips' PAYSLIPS_EMAILED audit row for the run) and paid batches are checked.
Options:
  A. Add the check in PayrunStepsService.unlock_run the day a filing feature lands — a comment marks the spot (B10).
  B. Invent a filing table now → not in any spec; L48 says no table without a source.
Chose: A — PROVISIONAL
Reason: nothing to check against; a check that always says "none" would be dead code pretending to be a rule.
Undo: n/a.

### ANSWER — Claude, 20 Dec 2026 00:45 IST, on Neha's behalf
**Confirmed: A.** L48 forbids a table with no source and rule 14 forbids a
control that does not act; a check that can only ever answer "none" is dead
code pretending to be a rule. Statutory filings (ECR, ESI return, PT
challan, Form 24Q) are a package of their own and are not started unasked.
What to do: nothing further in 8b. `20f1043` already leaves the comment
marking the spot in `PayrunStepsService.unlock_run` — keep it, tagged B10,
and name it in PACKAGE_LOG.md as a known gap so the filings package knows
where its check goes. The other two `until_paid` checks (paid batches,
released payslips) stand as built.

Status: ANSWERED


## B11 — Package 8b — Pay groups do not exist
Raised: 2026-12-20
Blocking: P13 "a company may have more than one pay group; the whole page is scoped to the selected one".
Tried: no pay_group table, column or route anywhere in app/; runs are per company and month only.
Options:
  A. F3 shows the selector with the one "Default pay group" plus the company name; multi-group (table, employee assignment, run scoping, RLS, isolation test) becomes its own package.
  B. Build pay groups inside 8b → a new tenant table and run scoping in a package whose job is the six-step UI.
Chose: A — PROVISIONAL
Reason: the selector is in place for the screen; scoping needs a data model nobody has specified (who belongs to which group, can a person move mid-year, one run per group per month?). Those are business answers.
Undo: none needed; B adds options to the same selector.
Question for Neha (business): does any customer need more than one pay group (e.g. different pay dates for staff and contract workers)? If yes, who decides an employee's group?


## B12 — Package 8b — "Salary processing on hold" (P36) has no model
Raised: 2026-12-20
Blocking: P36 — an employee on processing hold gets nothing computed (no gross, no statutory, no tax); P37 (payout hold) is different and must be stated on screen.
Tried: `payroll_holds` (8.4) is the PAYOUT hold: the item is still calculated and only left out of the payment file. Nothing in app/ skips an employee's calculation for a month.
Options:
  A. F6 shows both sub-steps; P36 lists nothing and states the difference from P37; the processing hold (a `mode` on payroll_holds or a new table, run skip, readiness, arrears on release) becomes its own small package.
  B. Build it inside 8b: a migration, a run-engine skip and statutory exclusion in a package whose job is the six-step UI.
Chose: A — PROVISIONAL
Reason: skipping an employee's calculation touches statutory totals and arrears on release, which is money-compute work (one PR per money WP).
Undo: none needed; B fills the same sub-step.
Question for Neha (business): is "processing on hold" (nothing computed, e.g. absconding) needed now, or is the payout hold enough for the first customers?


## B13 — Package 9A — browser checks (D2 route walk, A/D1 visual) need a human or a browser tool
Raised: 2026-12-20
Blocking: 9A D2 (open every ROUTE_ACCESS route, list grey/empty/erroring ones) and the prompt's 'open it in a browser' bar for A (flyout) and D1 (gap).
Tried: no browser tool or Playwright in this headless session; vitest covers behaviour (flyout 4 tests, D1 layout test) but not pixels.
Options:
  A. Neha (or a session with a browser) walks the routes after 9A is pushed; fixes follow in the same PR.
  B. Add Playwright to the repo and a route-walk smoke test (new dev dependency; Neha's call).
Chose: A — PROVISIONAL
Reason: adding a browser dependency is not a 9A change; the behaviour is already pinned by tests.
Undo: none.
Question for Neha: may I add Playwright (dev only) so route walks run in CI?


## B14 — Package 9A — reminders cannot reach a fully closed browser (no push service)
Raised: 2026-12-20
Blocking: 9A H3's "fires when the tab is closed". A quit browser can only be woken by Web Push, which needs VAPID keys, a push-subscription table and a sender (pywebpush) on the server.
Tried: built everything short of push: a service worker (`frontend/public/reminder-sw.js`); one channel per reminder (a system notification when the tab is behind, an in-app popup when it is in front); permission asked once, on the first reminder; email fallback (on by default more than 1 hour ahead) that always arrives.
Options:
  A. Ship without push; the calendar form says plainly "Reminders arrive while your browser is running; if it is closed, only the email reaches you."
  B. Add Web Push: VAPID keys in settings, a `push_subscriptions` tenant table with RLS, pywebpush in the beat sweep.
Chose: A — PROVISIONAL
Reason: B needs a new secret (VAPID private key), which Neha must create and keep in `.env`, and the agent never touches `.env`.
Undo: none; B adds a channel without changing A.
Question for Neha: do you want true push (reminders on a closed browser)? If yes, generate VAPID keys and I will build B.


## B15 — Package 9 — "a dropdown of the company's own bank accounts": the company has one
Raised: 2026-12-20
Blocking: P50 B2 asks for a dropdown of company bank accounts and a `company_bank_account_id` on each batch.
Tried: there is no company bank-accounts table. The payout account is one set of columns on `statutory_configs` (5.7).
Options:
  A. A batch copies the payout account (bank name, last four digits, IFSC) when it is made; the dropdown offers that one account.
  B. Add a `company_bank_accounts` tenant table (RLS), move the payout columns into it, and let a batch pick one.
Chose: A — PROVISIONAL
Reason: B is a data move of encrypted account numbers, which needs its own migration and review. A works today, and a batch keeps its account even if the payout setting later changes.
Undo: B adds a nullable `company_bank_account_id` beside the copied columns.
Question for Neha (business): do your customers pay salaries from more than one company bank account?


## B16 — Package 9 — cheque and cash payments are not modelled
Raised: 2026-12-20
Blocking: P49 shows Employee Payables as Bank Transfer · Cheques · Cash · Total.
Tried: an employee has no payment mode; everyone is paid by bank transfer, and people with no bank details are left out of the file.
Options:
  A. The outcome shows Bank Transfer, plus a separate count and amount of people left out; there are no Cheque or Cash blocks (Rule 14: no figure for something that does not exist).
  B. Add a payment mode per employee (bank, cheque, cash) and cheque/cash summaries per batch.
Chose: A — PROVISIONAL
Reason: B is a new employee field plus payslip and statement changes, which is business scope.
Undo: B adds blocks; nothing in A changes.
Question for Neha (business): do any of your customers pay salaries by cheque or cash?


## B17 — Package 9 Part C — when does an employee see a payslip, and Business Unit
Raised: 2026-12-20
Blocking: P53 says Release makes a payslip visible on My Payslips. Before this package, every finalized payslip was visible at once.
Chose (PROVISIONAL):
  - A company setting `payslip_release`: "on_finalize" (default, the old behaviour) or "manual" (visible only once released).
    Hold Back hides a payslip under either.
  - Only an explicit Release closes the unlock window (C2); "on_finalize" alone does not, or unlock would stop working for every company.
  - There is no Business Unit concept in the product, so there is no Business Unit filter or column (Rule 14).
  - "Generate" means a zip of the chosen payslip PDFs (at most 200 at a time).
Undo: set the default to "manual" with a one-line migration; the rest stays.
Question for Neha (business): should payslips stay hidden until HR releases them (manual) for new companies?


## B18 — Package 9 Part E — dashboard items the product does not have yet
Raised: 2026-12-20
Blocking: L22 asks for:
  - a scope by pay group and a filter by business unit;
  - counts of expense bills and of tax declarations awaiting proof;
  - statutory due dates;
  - a charting library.
Chose (PROVISIONAL):
  - No pay group, business unit, expense-bill or declaration widgets. None of these concepts exists, so there is nothing to show (Rule 14).
  - Claims cover reimbursements.
  - Due dates come from a company setting `statutory_due_days` ({"EPF": 15}, a day of the following month, 1–28). It is empty by default, and the screen says "Due day not set" (Spec 12: no statutory date in code).
    "Overdue" means the due date has passed. Payment to the authority is not tracked.
  - Charts are hand-built SVG on the design tokens, with no library. Nothing else in the app draws charts, SVG renders in jsdom tests (a library's responsive container renders nothing there), and no dependency is added.
  - `/payroll` still opens on the structure (package 5 fix 1). The dashboard sits in the nav after Pay Run.
Undo: each item is additive once its concept exists. Changing the landing page is a one-line change in router.tsx.
Questions for Neha (business): Do you need pay groups (several pay calendars in one company)? Should `/payroll` open on the dashboard?

## B19 — Package 10 — appraisal cycle pieces deferred or chosen provisionally
What is open:
  - Normalization: the backend move-employee route (PUT /normalization/{employee_id}) exists and is tested. The screen shows the spread and the targets, but there is no drag or move control yet.
  - Extension requests (section 35): an employee can request one, and the dashboard flags "Requested". Granting an extension belongs to package 11 (the deadline rules live there).
  - An anonymous multi-rater's ReviewRater row stays "pending" after they submit, so the status column cannot reveal who has submitted.
  - Templates have no hike switch. The wizard's Basic step offers "Include salary hike" and "Include normalization" on the cycle itself.
  - Publish reveals the outcome through final_score and band on the team strip. There is no employee-facing "my result" page yet (package 11 or 12).
Chose (PROVISIONAL): as above. Each is additive.
Undo: remove the Basic step toggles and read `modules.hike` from the template once templates carry it.
Questions for Neha (business): After a rater chooses to stay anonymous, should HR still see who they were? (Today nobody can, HR included.)

## B20 — Package 11 — override precedence and what the settings engine leaves for later
What is open:
  - Precedence changed. WP41 picked: person > employment type > department > location > group, and the oldest group first on a group tie. Package 11 (S7) sets: person > group > department > location > employment type > company > default, and a tie on one level goes to the most recently set override. Every override already saved now resolves by the new order; a person in two groups now gets the newer group override, not the older one.
  - Settings import copies company values only, never overrides (an override names a person, group or place of one company).
  - A money setting cannot change while a payroll run is processing (409). Runs awaiting approval are only named in the confirm message, not blocked.
Chose (PROVISIONAL): the package 11 order, as the prompt states it.
Undo: change `PRECEDENCE` in `app/core/settings_resolver.py` and the tie rule in `_newest_first`; the unit tests R1 (order) and R3 (ties) in `tests/unit/test_11_settings_resolver.py` fail on any change.
Questions for Neha (business): Should a group override beat a department override (today: yes), or should the department win?
