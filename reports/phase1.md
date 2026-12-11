# Phase 1 — permission matrix, package reports

## Package 1.2 — conversion and proof test
PR: #112   Branch: pkg/1.2-conversion (includes #111's commit and a merge of main 62464d3)
Gate: PASSED (plain gate; full suite 2456 passed, 1 skipped, TZ=UTC)

Built: `scripts/derive_permissions.py` reads every company route's live guard and generates the catalogue (`app/core/permission_catalogue.py`, 56 keys) and the route map (`tests/security/route_permissions.py`, 219 routes → key, level, scope). It refuses to write if any cell would change.
`has_permission` gains an optional `scope=` (default `own`, so 1.1 callers are unchanged), plus `scope_at_least` and `RouteRequirement`. No route changed.
Decided:
- Measured on main 62464d3: 266 routes, 219 company-guarded (ws says 248), 27 platform, 114 bare. The extra 21 bare routes are payroll routes reaching `require_company_role()` through `get_company_user`, which ws's grep missed. They got the "own records" default, with manager scope `own` (bank, salary, payslips, statements).
- Owner expansion applied before deriving (ws §4): `payroll.runs` and `hr.employees` give owner operate, the same as hr_admin. Mutation M2 proves the test catches an owner=`view` encoding.
- The only real conflict is `companies/me`, split as ws said: `company.profile` (owner+hr operate, everyone view) and `company.lifecycle` (owner only).
- Scope classes per ws (all four → own; manager without employee → team; else company) separate every other role set, so levels follow the verb (GET view, write operate), with configure for writes on 10 settings keys.
- The eleven to watch got the plan's defaults. F&F view and verify/unverify education and experience (5 routes × manager, employee = 10 cells) are narrower than the guard, because the service already refuses those roles by role alone. The test proves each one answers 403 over HTTP today.
- Separate keys so one cell can say what the plan says: `hr.employee_edit` (own or HR, manager own only), `hr.resignation_submit` vs `hr.resignations`, `hr.fnf` vs `hr.clearance`, `hr.employee_export`.
- Scope on bare routes describes the rule; the service still filters records. Manager gets team on time and leave, performance and projects keys, and own elsewhere.
- Worked in a git worktree (`../EMS-phase1`) with a symlink to `.env`, so the main checkout stays untouched.
Tests: `tests/security/test_permission_equivalence.py` (7 tests: 219×4 = 876 cells vs the old guard, the POLICY reading vs the live guard, the catalogue closed both ways, super_admin refused, narrowed cells 403 today). `tests/rules/test_1_8_permission_scope.py` (2). Red runs: empty catalogue (the pre-1.2 state) → 2 FAILED. Mutations: M1 scope check removed → equivalence + R10 FAILED; M2 owner=view on payroll.runs → 10 owner cells FAILED; M3 employee view/company on hr.fnf → narrowed cell FAILED; M4 guard without owner expansion → live-guard test FAILED (58 cells); M5 service stops refusing F&F → narrowed 403 test FAILED (200). M6 a narrowed route renamed out of reach → FAILED (all 10 narrowed cells must be found). All restored; `grep -rn MUTATION` empty.
Open for Neha: none.

## Package 1.3 — identity routes switched to the matrix
PR: #113   Branch: pkg/1.3-identity (stacked on pkg/1.2-conversion)
Gate: PASSED (full suite 2461 passed, 1 skipped, TZ=UTC)

Built: `require_permission(key, level, scope)` in `app/core/dependencies.py`: refuses super_admin, then asks `has_permission` with the caller's company and role; a refusal is the same 403 and message as `require_company_role`. All 16 identity company routes switched (ws §4 says "two routes"; the identity router holds 16 company routes, 14 `companies` + 2 `users`, and the package is the whole module).
The guard reports `_guard = "require_permission"` (Neha's call), carries its `RouteRequirement` as `_permission`, and exposes the catalogue-default admitted roles as `_allowed_roles` (empty when all four, like `require_company_role()`).
Decided:
- `test_route_access_matrix.py`: the accepted company guards are now `COMPANY_GUARDS = {require_company_role, require_permission}` (line 226 and the company-route check); `require_company_role` leaves the set in 1.9. `test_route_policy_roles_match_code` compares admitted sets (owner wherever hr_admin) on both sides (agreed plan point 2). No behaviour assertion changed; POLICY untouched.
- `tests/security/route_permissions.py` stays whole as the frozen record of all 219 routes. The equivalence test asserts each converted route's own requirement equals its map entry, and pins `cells == len(ROUTE_PERMISSIONS) * 4 == 876` (ws §4); the same pin was backported to #112.
- `scripts/derive_permissions.py` now refuses to run once any route uses `require_permission`, so it can't regenerate a partly converted matrix.
- One extra query per request on converted routes (the `role_permissions` lookup, on the request's existing tenant session).
Tests: `tests/rules/test_1_8_permission_guard.py` (5: identity fully converted, a stored row closes POST locations for HR, a stored row opens it for an employee, super_admin refused, unknown key fails at import). Real red before the switch: G1, G2, G3 FAILED on assertions. Mutations: M1 guard ignores the matrix → G2 + wrong-role 403 FAILED; M2 create-location needs only view → equivalence (manager, employee old=False new=True) + wrong-role FAILED; M3 deactivate pointed at company.profile → equivalence + test_gap6 FAILED; M4 administrators list raised to operate (same yes/no for every role) → route-vs-map drift FAILED. All restored. Existing identity tests unchanged.
Open for Neha: none.

## Package 1.4 — HR routes switched to the matrix
PR: #114   Branch: pkg/1.4-hr (stacked on pkg/1.3-identity)
Gate: PASSED (full suite 2462 passed, 1 skipped, TZ=UTC)

Built: all 39 HR router company routes (34 `employees`, 5 `departments`) now use `require_permission`, each with exactly its recorded requirement. Includes the five deliberately narrowed routes (F&F view, verify/unverify education and experience), now refused at the guard for manager and employee.
Decided:
- `POLICY` records the narrowed guard for those 5 (`AUTHENTICATED` → `ROLES(hr_admin, owner)`), so `test_wrong_role_returns_403` now checks manager, employee and super_admin get 403 on them. The equivalence test keeps "old guard admitted" pinned for the 10 narrowed cells and asserts the matrix says no; they stay inside the 876.
- Edge response change, judged acceptable: a manager or employee asking for F&F on a nonexistent or other-company employee id used to get 404 (service looked the employee up first) and now gets 403 from the guard, the same as every role-gated route. Nothing about the record's existence is revealed either way; for real records the answer is unchanged (403). No existing test asserted the old 404.
- Employee documents (`/documents/...`, key `hr.employee_documents`) live in the platform router, so they switch in 1.5.
Tests: `test_G1` gains the HR router; red before the switch (HR routes still on `require_company_role`), green after. Mutations: M1 employee edit raised to company scope → equivalence + existing `test_own_employee_may_only_update_contact_fields` FAILED; M2 F&F pointed at `hr.employee_edit` view → equivalence (3) + `test_route_policy_roles_match_code` + `test_wrong_role_returns_403` FAILED. All restored.
Open for Neha: none.

## Package 1.5 — platform routes switched to the matrix
PR: #115   Branch: pkg/1.5-platform (stacked on pkg/1.4-hr)
Gate: PASSED (full suite 2463 passed, 1 skipped, TZ=UTC)

Built: all 19 platform router company routes (announcements 3, audit logs 3, dashboard, employee documents 4, files 2, jobs, notifications 3, regions, search) use `require_permission`, each with exactly its recorded requirement.
Decided:
- Employee documents switch here because they live in the platform router; their key stays `hr.employee_documents` (own or HR, per the plan's eleven).
- The router's own `user.role in HR_LEVEL_ROLES` checks (audit/doc filtering at lines ~515 and ~666) are record filtering, not access; left as they are.
Tests: `test_G1` gains the platform router; red before the switch, green after. Mutations: M1 delete employee document lowered to own scope → `test_wrong_role_returns_403` FAILED (manager and employee got past the guard); M2 create announcement lowered to own scope → route-vs-map drift FAILED (no yes/no answer changes, since employees hold only view, so the drift check is the safety net). All restored.
Open for Neha: none.

## Package 1.6 — time and leave routes switched to the matrix
PR: #116   Branch: pkg/1.6-time-leave (stacked on pkg/1.5-platform)
Gate: PASSED (full suite 2464 passed, 1 skipped, TZ=UTC)

Built: all 36 time and leave router company routes (attendance 13, shifts 7, leaves 7, holidays 6, leave types 3) use `require_permission`, each with exactly its recorded requirement.
Decided:
- Leave decide (`PUT /leaves/{id}`) and regularization approve stay at operate/own at the guard: every role reached them through the bare guard, and the reporting-chain rule that decides who may approve stays in the service. The manager's team scope on these keys describes that rule for the screen.
Tests: `test_G1` gains the time and leave router; red before the switch, green after. Mutations: M1 regularization approve raised to company scope → equivalence + 4 existing `test_4_3_regularization` rules FAILED (managers lost approval); M2 HR attendance edit lowered to own scope → existing `test_attack_surface::test_employee_cannot_regularize_attendance` + equivalence + `test_route_policy_roles_match_code` + `test_wrong_role_returns_403` FAILED. All restored.
Open for Neha: none.

## Package 1.7 — payroll routes switched to the matrix
PR: #117   Branch: pkg/1.7-payroll (stacked on pkg/1.6-time-leave)
Gate: PASSED (full suite 2465 passed, 1 skipped, TZ=UTC, on its own test DB and Redis index; two earlier runs each had 1 failure from a concurrent pytest session sharing Redis)

Built: all 47 payroll router company routes use `require_permission`, each with exactly its recorded requirement, including the 21 that reached the bare guard through `get_company_user`. The 4 platform payroll routes and the 3 reference reads (`require_platform_role` / `require_role`) are not company routes and keep their guards.
Decided:
- Not split, despite ws §3's note: the 47 routes live in one router file, so the package is 3 files (router, G1 test, report), far under the fifteen-file cap.
- `require_role` (the reference reads: statutory rates, PT slabs, tax slabs, readable by HR and super admin) is not a company guard and stays; 1.9 removes only `require_company_role` and `get_company_user`.
Tests: `test_G1` gains the payroll router; red before the switch, green after. Mutations: M1 payroll run detail lowered to own scope → route-vs-map drift FAILED (only owner and HR hold anything on `payroll.runs`, so no yes/no changes and the drift check is the net); M2 reveal own bank account raised to company scope → equivalence FAILED (employees and managers lose their own account). All restored.
Open for Neha: none.

## Package 1.8 — performance and projects routes switched to the matrix
PR: "Phase 1 completion (1.8, 1.9) + Phase 2 settings registry" (supersedes #118)   Branch: phase/2-settings-registry
Gate: see the PR description

Built: all 29 performance and 33 projects router company routes use `require_permission` with their recorded requirement. Every company route in the app is now on the matrix.
Decided:
- CI failed three times on `test_route_policy_roles_match_code`: `require_permission` reports no roles when every company role is admitted (the same shape a bare guard had), and two performance routes (`GET /performance/goals/{employee_id}`, `GET /performance/summary/{employee_id}`) are recorded in POLICY as `ROLES(hr_admin, manager, employee)`, which with owner expansion is all four. The test now compares admitted sets on both sides, treating "no roles" as all four. POLICY was not changed to AUTHENTICATED, because that would drop the super-admin 403 check those two routes get from `test_wrong_role_returns_403`. That a company guard is present at all stays enforced by `test_route_policy_central_guards`.
- Rebased onto main (1.1 to 1.7 squash-merged) instead of merging main in. Shipped in one PR with 1.9 and phase 2; #118 is closed as superseded.
Tests: red reproduced locally before the fix (`1 failed`). Mutation: `GET /performance/goals/{employee_id}` narrowed to team scope → `test_route_policy_roles_match_code` FAILED naming that route; reverted, `grep -rn MUTATION` empty.
Open for Neha: none.

## Package 1.9 — old guard deleted, Roles and permissions screen
PR: "Phase 1 completion (1.8, 1.9) + Phase 2 settings registry"   Branch: phase/2-settings-registry
Gate: see the PR description

Built: `require_company_role` and `get_company_user` are deleted; `require_permission` is the only company-route guard. `GET/PUT /companies/me/permissions` (Spec 10.2a, amended first) read and change the company's matrix; new catalogue key `company.permissions`. Screen at `/settings/permissions`: features grouped by area, the four roles across the top, a level control and scope dropdown per editable cell, defaults shown under changed cells, one Save top right.
Decided:
- Who edits: owner configures, HR admin views, manager and employee none (narrow by default; see question 1).
- The owner column is fixed and nobody changes their own role's cells, so a company can neither lock itself out nor escalate itself.
- Only the owner changes the `company.permissions` row (Neha, on #119). The owner can delegate the screen by raising HR admin to configure on it; the delegate can then edit every other key but cannot grant anyone configure on `company.permissions`. Without this a delegated HR admin could give a manager configure there, and that manager could then raise HR admin: two steps to full access.
- Only own, team and company scopes are settable: no service narrows records by department or location yet. Screen cells are always `direct`; `request` waits for the approval engine (phase 4).
- A cell set back to its default deletes the override row; unchanged cells are skipped; one `PERMISSIONS_UPDATED` audit row per save lists each changed cell's from and to. Both routes 30/min per user.
- The 876-cell proof stays pinned to the 219 phase-1 routes in `ROUTE_PERMISSIONS`; routes added after phase 1 go in `ADDED_ROUTE_PERMISSIONS`. The live-guard reading test became `test_the_old_guard_is_gone`.
- An earlier, unpushed 1.9 (`pkg/1.9-remove-old-guard`, `pkg/1.9b-permissions-screen`) gave HR admin configure with no own-role rule, accepted department/location scopes and audited unchanged cells. Superseded; its screen and spec section were reused and tightened.
- The matrix decides whether a route opens. Services still apply their own role rules to which records come back, so widening a grant may not show more records until those services read the matrix too.
Tests: `tests/rules/test_1_9_roles_permissions.py` (R1 to R11, 19 cases). R11 mutation: the owner-only check removed → FAILED with `assert 200 == 422`; reverted. Written after the code in this package, so there is no pre-code red; load-bearing shown by mutation instead. Frontend `RolesPermissionsPage.test.tsx` (7): mutation "ignore the server's editable flag" → 2 FAILED, reverted.
Open for Neha: none (question 1 answered).
