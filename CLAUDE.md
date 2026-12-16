# EMS Pro

Multi-tenant HRMS + Payroll + Projects SaaS platform.
FastAPI · PostgreSQL 16 (FORCE RLS) · SQLAlchemy 2.0 (sync) · Alembic · Redis · Celery · React + TypeScript + Vite.

## How we work (read first)

The owner is Bhavdeep, a junior Python developer. Claude coordinates; coding agents write code; Bhavdeep runs, pushes and merges.
- Be direct and evidence-based. Check every claim against the real code or raw command output. Say "I cannot confirm" when you cannot.
- Keep replies short and scannable. Never cut accuracy. Explain each command in plain words and say what its output proves.
- After an agent report give a per-rule YES/NO with a confidence. Only Bhavdeep's own terminal runs count as proof.
- Decide industry-standard technical and security rules yourself (Zoho-class multi-tenant HRMS). Ask only business questions.
- Max about 3 rounds per sub-feature. Include everything related in one round. Nothing small stays open when a sub-feature is Done.
- Backend-first: a sub-feature is Done when its backend is complete and tested. Frontend problems go to the "frontend to fix later" list.
- **Virtualenv rule: always use `venv/` (e.g., `venv/bin/pytest`, `venv/bin/ruff`, `venv/bin/mypy`, `venv/bin/mutmut`), NEVER `.venv/`.** `.venv/` is incomplete and missing `reportlab`, `python-docx`, `pillow`, `lxml`, and `mutmut`.
- **Before any `git push`: run `scripts/preflight.sh` and let it pass.** A push that fails CI on lint, types, a migration head or a frontend test is a push that skipped preflight. CI's long test run is for finding real failures, not typos.
- Never `git push`. Never touch `.env`. Never print secrets. Never `git checkout/switch/restore/reset/stash` unless Bhavdeep asks.
- Agent prompts live in the repo root as `ws_*.md` (excluded from git). Read the newest ones for the exact standing rules.

## The specification

**`docs/EMS_PRO_DEV_SPEC.md` is the single source of truth.** If code and spec disagree, the spec wins, or the spec is amended first.
Do not invent a schema, route or convention the spec already defines. If something is missing, propose it for the spec first.

## Where the build is (November 2026)

Backend: All 7 modules complete (45 of 45 sub-features done, 100%).
Latest checks on `feat/final-gaps`: `ruff check .`, `ruff format --check .`, `mypy app`,
one alembic head `5c60ecccd8c9`, full pytest 2264 tests collected and passing.

**Who to ask:** Bhavdeep is the only person to ask. There is no other reviewer in the loop. Ask him business questions only, in plain words, one at a time.
Technical choices are made by you and written in the report. Tracker items marked "senior question" are open business decisions: list them for Bhavdeep, do not guess.

### Module 1 Identity / workspace: DONE (7 of 7). Tests in `tests/rules/test_1_*`

| ID | Sub-feature | PR / proof |
|---|---|---|
| 1.1 | Login and tokens | #14 (4de4e1e), 1.1b #16 (e3cd950); 31 rule tests |
| 1.2 | Company registration and approval | #15 (5c17059); 24 tests |
| 1.3 | Activation and invites | #17 (c8ce7c9); 11 tests |
| 1.4 | Password reset | commits b38c886 to ed892ac, CI fixes c1de94a, 15d6992; 44 tests |
| 1.5 | Workspaces | #21 (69931f2), #22 (ae79b40); 27 tests |
| 1.6 | Locations and branches | #23 (5b4d086); 39 tests. Tracker PR cell still has the placeholder "[copy 1.6 test counts here]" |
| 1.7 | Roles and role change | #24 (9e7cb84); follow-ups #25 (8f8d5eb: reserved subdomains, country by platform admin only, reactivation), #26 (c14b95b: manager role) |

Frontend tests for module 1 are done (LoginPage, RegisterCompanyPage, ActivatePage, ForgotPasswordPage, CreateWorkspacePage, LocationListPage, SettingsPage).

### Module 2 HR: DONE (6 of 6)

| ID | Sub-feature | PR / proof |
|---|---|---|
| 2.1 | Departments | #27 (0dd0c08); suite 631 |
| 2.2 | Onboarding and directory | #28 (acf8562); suite 649; fixed manager loops |
| 2.3 | Profile and editing | #29 (ceea622) edit rules; #30 (855424f) five new profile-section tables with RLS, 22 routes |
| 2.4 | Bulk actions and export | #31 (7ec4374); #32 (5776050) export screen fix |
| 2.5 | Employee documents | #33 (59e32c2); suite 871 |
| 2.6 | Resignation, termination, F&F | #34 (eaf21bd) |

### Module 3 Platform: DONE (6 of 6)

| ID | Sub-feature | PR / proof |
|---|---|---|
| 3.1 | Announcements | #37 (d119490) |
| 3.2 | Notifications | #37 |
| 3.3 | Files and vault | #36 (1bf5f4b) |
| 3.4 | Global search | #37 |
| 3.5 | Audit logs | #35 (ce15656) |
| 3.6 | Background jobs | #35 |

The three known problems (file signing, jobs leak, dev-database leftovers) are closed with proof. The tracker "Known problems" block is up to date.

### Frontend vitest status: modules 1, 2 and 3 DONE

Module 3: PR #38 (merge 9aef204). Module 2: PR #40 (merge e8d3fd2). Date fix for backend tests: PR #39 (merge c628056).
On main: 16 test files passed + 2 skipped (`Module2Gaps`, `Module3Gaps`, only `it.todo` lines); 85 passed, 30 todo, identical on repeated runs. Lint 0 errors; build passes.
Frontend tests are proven by deliberate breaks (module 2: M1 to M12, module 3: M1 to M7). Missing screens are recorded as `it.todo("GAP: ...")`, never as red tests.
Modules 4 to 7 have no frontend tests yet. CI runs only `npm run build` for the frontend, not `npm test`; adding it is Bhavdeep's decision. Never touch `.github`.

### Module 4 Time and leave: DONE (7 of 7). Module folder `app/modules/time_leave/`

Tracker proof columns: Works, Bad input rejected, Own / team scope, Other company 404, Dates and overlaps, Balance, Approver = reporting chain, Status flow, Tests, CI green.

| ID | Sub-feature | Status |
|---|---|---|
| 4.1 | Shifts | Complete, tests in `tests/rules/test_4_1_shifts.py` |
| 4.2 | Punch in / out | Complete, tests in `tests/rules/test_4_2_punch.py` |
| 4.3 | Regularization | Complete, tests in `tests/rules/test_4_3_regularization.py` |
| 4.4 | Monthly attendance calendar | Complete, tests in `tests/rules/test_4_4_attendance_calendar.py` |
| 4.5 | Leave types and balances | Complete, tests in `tests/rules/test_4_5_leave_types_balances.py` |
| 4.6 | Leave requests and approvals | Complete, tests in `tests/rules/test_4_6_leave_requests.py` |
| 4.7 | Holidays | Complete, tests in `tests/rules/test_4_7_holidays.py` |

### Module 5 Payroll: DONE (10 of 10). Folder `app/modules/payroll/`

Proof columns: Works, Bad input rejected, HR-only / own payslip, Other company 404, Money exact (Decimal, half-up), Official rates and dates, Salary and bank hidden, Locked after approval, Audit logged, Tests, CI green.

| ID | Sub-feature | Status |
|---|---|---|
| 5.1 | Salary structures | Complete |
| 5.2 | Statutory rates and tax slabs | Complete (with mid-year revisions) |
| 5.3 | Salary assignment and revisions | Complete |
| 5.4 | Payroll runs | Complete |
| 5.5 | Payslips | Complete |
| 5.6 | Reimbursements | Complete |
| 5.7 | Payout accounts | Complete |
| 5.8 | Statutory configurations & PT Slabs | Complete |
| 5.9 | Rate change drafts & mid-year revisions | Complete |
| 5.10 | Mark payroll run as paid | Complete |

### Module 6 Performance: DONE (5 of 5). Folder `app/modules/performance/`

Proof columns: Works, Bad input rejected, Own / team scope, Other company 404, Right employee looked up, Status flow, Tests, CI green.

| ID | Sub-feature | PR / proof |
|---|---|---|
| 6.1 | Appraisal cycles | PR #51 (c7884e5) |
| 6.2 | Goals | PR #51 (c7884e5) |
| 6.3 | Self and manager reviews | PR #52 (merge complete) |
| 6.4 | PIPs | PR #53 (e7eb9b0) |
| 6.5 | Performance summary | PR #52 (merge complete) |

Backend complete; 53 rule tests passing across modules 6.1 to 6.5. Frontend test files created in `frontend/src/modules/performance/tests/`.

### Module 7 Projects: DONE (7 of 7). Folder `app/modules/projects/`

Proof columns: Works, Bad input rejected, Member / manager scope, Other company 404, Cost and salary hidden, Approved entries locked, Tests, CI green.

| ID | Sub-feature | Status |
|---|---|---|
| 7.1 | Projects | Complete |
| 7.2 | Tasks and board | Complete |
| 7.3 | Milestones | Complete |
| 7.4 | Members and rates | Complete |
| 7.5 | Time entries | Complete |
| 7.6 | Comments and documents | Complete |
| 7.7 | Summary, budget and hourly cost proration | Complete |

Order of work: module 4 next, then 5, 6, 7 (the tracker order). Before starting any sub-feature, Bhavdeep writes "My rules" in the tracker; wait for them when they are empty.
For one sub-feature at a time, follow the same routine as modules 1 to 3: tests first (real red), build, fix round, mutation checks, gates, PR, tracker cells.
Where a sub-feature touches money, files or personal data, re-read the Rules that are never relaxed first.

## Structure: every module has exactly these five files

```
app/modules/<name>/
  models.py      SQLAlchemy tables only        no logic
  schemas.py     Pydantic request/response     no logic
  repository.py  database queries only         no business rules, no HTTP
  service.py     business rules only           no SQL, no HTTP
  router.py      HTTP routes only              no business rules, no SQL
```

Modules: `identity · hr · time_leave · performance · payroll · projects · platform`. Reference: `app/modules/identity/`.

## Rules that are never relaxed

1. Every tenant table inherits `TenantBase` and gets an RLS policy in the same migration (Spec §8). Exceptions: `users`, `refresh_tokens`, `audit_logs`. Do not "fix" them.
2. Every new tenant table gets an isolation test in the same change.
3. `company_id` comes from the verified JWT only, never from body, path, query or header.
4. Money is `Decimal` with explicit `ROUND_HALF_UP`. Never `float`.
5. No statutory rate, slab or threshold as a literal in Python. They live in tables (Spec §12).
6. UUID primary keys. `TIMESTAMPTZ`, UTC, via `app/core/time.py::utcnow()`.
7. Services raise `AppError` subclasses, never `HTTPException`.
8. Services own the commit. Repositories never commit.
9. Another tenant's resource returns 404, not 403. Missing and not-allowed give the same 404.
10. Never log or return passwords, tokens, Aadhaar, PAN or bank details. `AuditService.record` rejects unsafe `details`.
11. Tests are written first, in the same work package as the feature.
12. Never `alembic downgrade`. Agents never run `alembic upgrade` by hand: the test suite migrates its own test database.

## Conventions that already exist (reuse them)

- Roles: every company route uses `require_permission(key, level, scope)` (the permission matrix; the old `require_company_role` was deleted in package 1.9), which refuses super admin. A new key goes in `app/core/permission_catalogue.py` and a new company route in `ADDED_ROUTE_PERMISSIONS` (`tests/security/route_permissions.py`). Companies change grants on the Roles and permissions screen (`/companies/me/permissions`, Spec 10.2a). Platform routes use `require_platform_role()`. The route-policy security test (`tests/security/test_route_access_matrix.py`) strictly enforces both: the suite fails if any route uses neither guard, if a company route lists super admin, or if a platform route lists any other role. `HR_LEVEL_ROLES` = `(UserRole.hr_admin, UserRole.owner)`. Platform statistics surface operates under `/platform/stats`: `GET /platform/stats/overview`, `GET /platform/stats/companies`, `GET /platform/stats/payroll`, `GET /platform/stats/activity`, `GET /platform/stats/platform-health`.
- Support Access: Owner-granted, time-limited support access is the NEXT branch. Nothing in this branch grants super admin company access by any route.
- Rate limits: `@limiter.limit("N/minute", key_func=get_user_or_ip_key)` with `request: Request`. Every limited route has a 429 test.
- Errors: `ValidationError` 422, `ForbiddenError` 403, `NotFoundError` 404, `ConflictError` 409, `PayloadTooLargeError` 413.
- Audit: `AuditService.record(company_id, actor, action, entity_type, entity_id, details)` in the same commit as the change.
  IP, user agent and request id come from `app/core/audit_context.py` (set by `AuditContextMiddleware`).
- Jobs: `app/core/jobs.py` (`register_job`, `authorize_export_job`). Job status and download: starter or HR-level of the same company only.
  Exports expire after 24h (daily cleanup task). Audit export capped at 100,000 rows.
- Files: upload through `validate_document_upload` and `read_upload_file_capped` (pdf, jpg, jpeg, png, docx; 25 MB; 413/422);
  stored `{UPLOAD_DIR}/{company_id}/{uuid}.{ext}`; signed link 600 s; link only for uploader, HR-level, or someone who can see the attached project;
  employee-document files never open through the generic link. `build_signed_url` signs without audit; `generate_signed_url(user)` is audited and checked.
- Announcements: company-wide posts HR-level only; manager posts only to own or headed department (role must be `all`); soft-deleted department hides its posts. Since phase 3 the audience is a group (`announcements.group_id`): a department post uses that department's product-kept group, HR may post to any group, visibility is live group membership, and a group in use cannot be deleted. Groups engine: `GroupService.member_ids/is_member` (`app/modules/hr/service.py`).
- Notifications: own only; `action_url` must be a relative app path (no `//`, backslash, scheme, spaces, control characters); daily cleanup of read ones older than 90 days at 02:30 UTC.
- Search: 2 to 100 chars, escaped `% _ \`, limit 10 per kind in SQL; HR-level sees all with email/code, manager sees team with email/code, others see name + department only.

## Testing rules

- Tests never write into the dev database `ems_pro`. They use `ems_pro_test` (`TEST_DATABASE_URL`); `tests/conftest.py` refuses the dev database.
  Celery tasks open their own session: patch `get_task_db_session`. Upload folder is isolated per test (autouse fixture).
- No local paths in app or tests. Tests must not depend on `.env`. Never `monkeypatch.undo()`. Never run two pytest processes at once.
- Tests first with a real red result (the assertion failing, not a setup error). Then mutations one at a time: edit the real code, copy the raw `FAILED` line, revert, show it passes. `grep -rn MUTATION app tests` must print nothing at the end.
- Gates run once at the end on the whole repo: `ruff check .`, `ruff format --check .`, `mypy app`, `alembic heads`,
  CI-style `CELERY_TASK_ALWAYS_EAGER=false pytest <every new or changed test file> tests/security tests/unit -q -rs`, then full `pytest -q -rs`. `git status --short` empty.
- Dates: never type a date into a test when a rule compares it with today (resignation, leave start, "not in the future", exit dates). Compute it from `app.core.time.utcnow()`.
  A fixed date is fine only when it is just stored or compared with other fixed dates. (A hard-coded 2026-10-31 turned CI red on 1 Nov 2026, PR #39.)
- Frontend tests (vitest): render the real page, act with userEvent, assert what the user sees or the request sent. Mock only the network layer.
  Never define the rule inside the test, no `any`. Rules proven by backend tests do not belong there. A missing or wrong UI becomes `it.todo("GAP: ...")` and goes in the report; do not fix app code or commit red tests.

## Deploy steps

Production runs the `scripts/setup.sh` steps (migrate, then the reference-data seeds: industry presets, statutory rates, professional-tax and income-tax slabs) after every release, and a new tax year needs a new tax set (income-tax slabs, and PF/ESI/professional-tax rows if they changed) added before 1 April, or payroll runs for that year return 409. Production must also run the Celery beat process (one instance), which drives the daily rate check of the platform's rate sources and the daily project budget alerts task (`check-project-budget-alerts-daily`, running daily at 05:00 UTC).

## Commands

```bash
docker compose up -d                              # Postgres + Redis
alembic upgrade head                              # migrations (Bhavdeep runs this, as ems_owner)
uvicorn app.main:app --reload                     # API at localhost:8000/docs
celery -A app.workers.celery_app worker -l info   # worker
celery -A app.workers.celery_app beat -l info     # scheduler, ONE instance only
cd frontend && npm run dev                        # frontend at localhost:5173

ruff check . && ruff format --check .             # lint
mypy app/                                         # types
pytest -q -rs                                     # tests
cd frontend && npm run lint && npm run build && npm test
```

## Tracker sheet cells (Bhavdeep's EMS_Pro_Tracker_1)

Per sub-feature give, each in its own code box and numbered: Area (short names), Before (worded positively: what was already in place), After,
Rules (1 to 10 plain lines), PR (same number in both rows when one PR covers two sub-features), Commits (hash + one-line message, separate cell),
PR history (2 lines), and PR proof ticks (Works, Bad input rejected, Right roles only, Own record / own team only, Other company 404, Personal data hidden,
Manager chain valid, Status flow correct, Audit logged, Tests, CI green; use N/A with a reason).

## Frontend to fix later (running list, backend-first)

- Super admin sidebar: the AppLayout.tsx sidebar still shows super admin the Pay Runs, Payroll Setup, My Payslips, Reimbursements, Performance Cycles, Team Reviews, Projects and Timesheets entries, which now all return 403; super admin should see the platform stats screens instead.
- Module 1/2: forgot/reset password company code, country editing, roles screen, head office active toggle, 2.3 profile section screens, 2.5 employee documents screens (upload broken, list/download routes new), 2.6 screens (withdraw button, clearance queue, limited view, "exit scheduled" status, reason/notes/remark fields, notice defaults screen, employee FnF view after exit), real-Celery export check, `EmployeeListPage` reads `result.file_name` (job result is now only `row_count`/`expires_at`; unverified), hand-typed vs generated API types.
- Module 3: announcement create form with department choice and poster delete button; search results screen (the Ctrl+K modal does not call `/search`; `url` may be null); notification `action_url` may be null; audit logs page and export/download buttons; job progress/failure messages; project document upload errors for wrong type (422) and size (413) and the allowed-types list; phone apostrophe in CSV.

- Found by the frontend test rounds: `DepartmentListPage.tsx` (about lines 199 and 202) appears to send the untrimmed name to the API (the backend trims it; unconfirmed whether `name` is trimmed earlier);
  the project upload picker (3.3) allows `.doc .xlsx .xls .zip` and its hint mentions XLSX and ZIP, but only pdf, jpg, jpeg, png, docx are valid; the upload `<label>` is not linked to its input;
  `NotificationBell`, `ProjectDetailPage` and `TodayAttendanceCard` swallow errors silently; the terminate flow (2.6) has no frontend test; two `catch (err: any)` in `ProjectDetailPage.tsx`;
  the Ctrl+K search modal does not call `/search`. All `it.todo` lines are in `Module2Gaps.test.tsx` (15) and `Module3Gaps.test.tsx` (13).

## Parked on purpose

Antivirus scanning, encryption at rest, S3 storage backend, ex-employee statement delivery, "correct settlement" after freeze, company timezone for exit date (UTC),
attendance/leave interplay for exited employees, employee PAN. Old fake test companies in the local `ems_pro` dev database are harmless and kept.

## Accuracy note

Indian statutory payroll rates in Spec §12 come from the project's research document and are not independently verified. Confirm every rate against its official source
(EPFO, ESIC, State PT authority, Income Tax Department) and record the `source_note` before it computes anyone's real pay. Never present an unverified rate as current law.
