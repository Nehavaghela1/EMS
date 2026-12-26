# Screen gaps audit: what the backend can do that no screen exposes

Branch `audit/screen-gaps`, cut from `origin/main` at `57ff50c`. This is a report only. No code was changed.

## Read this first

- **Nothing was checked visually.** I had no browser. The dev server running on this machine serves the in-progress package 22 branch, not `main`, so it would have shown the wrong code. Every row in this report is **not visually checked**. All findings come from reading code and from grep.
- **No tests or database were used.** I ran no pytest, no alembic and no app start-up. The settings and permission catalogues were loaded with a read-only Python script to list their keys. Nothing was written.
- **Evidence** is given as `file:line` from the repo root. Where I say "no screen", the grep that proves it is quoted. All greps exclude `__tests__`, `*.test.*` and `types.gen.ts`.
- **How routes were matched to screens.** For each module, every router endpoint was matched to a frontend caller in two ways:
  1. a search for distinctive path segments;
  2. a check that each exported api function is imported by a page or component. An api function nobody imports counts as unreachable.

  Full-URL text matching was not trusted.

### Corrections to the prompt

The prompt asked me to confirm the facts it gave. These five turned out wrong or out of date:

1. **The catalogue has 174 setting keys, not 106.** All 174 were checked (Table 4).
2. **The "faster first pass" grep is wrong for three of its four modules.** `resolve_for|settings_service|settings_for` does not match the class name `SettingsService`.
   - Onboarding reads settings: `app/modules/onboarding/service.py:151-161`.
   - Platform reads settings: `app/modules/platform/service.py:532, 3126`.
   - Projects reads settings: `app/modules/projects/service.py:66-86` and `time_service.py:126`.
   - Only **performance** reads none. `git grep -nE "SettingsService|CompanySettingsReader|resolve_for" -- app/modules/performance` prints nothing.
3. **`privacy.birthday` "Each employee chooses" does have a per-employee field.**
   - The field: `Employee.share_birthday`, `share_anniversary` and `share_mobile` (`app/modules/hr/models.py:281-283`).
   - Who writes it: `PUT /me/privacy` (`app/modules/hr/router.py:1762`).
   - Who reads it: `celebrations()` (`app/modules/hr/contacts_service.py:327-335`), which applies it.
   - What is missing is the **screen**. Every field defaults to `True`, so in practice "Each employee chooses" still behaves like "Shown" (Table 6).
4. **`privacy.search_by_mobile` and `profile.photo_updated_by` are displayed.** The prompt says they are not shown. In fact the generic settings box page (`frontend/src/modules/settings/pages/SettingsBoxPage.tsx:44-53`) renders every catalogue key of its box and page. The server returns every key the viewer may see (`app/modules/identity/service.py:2842-2848, 2969-2986`). So both appear under HR settings > People, where they are dead but **look configurable**. That makes them worse than undisplayed.
5. **Performance has 14 dead settings, not 13.** `performance.weights_must_total_100` is also dead.

---

## Persona coverage at a glance

| Module | Employee | Manager | HR | Admin / owner |
|---|---|---|---|---|
| identity | yes, complete except "sign out everywhere" | same as employee | yes, complete | partial: cannot close the company. Super admin cannot deactivate a company or correct PAN, GST or country |
| hr | partial: no profile sections, contacts, privacy or custom fields | partial: no resignation queue; `/assets` is blocked at team scope | partial: no probation decision, asset edit, F&F asset override or custom-field values | mostly complete: cannot edit field sections; cannot set a designation's department |
| time_leave | yes; cannot see own penalties | yes; cannot see team penalties | partial: no export, direct attendance edit or department shift assignment | partial: cannot create a leave type; 9 of 16 leave-type fields not editable |
| payroll | nearly complete: own statutory IDs missing | complete | partial: no PF settings; no bonus, recovery or LOP-reversal creation; LOP override does nothing | partial: 5 statutory fields and 1 component flag not editable |
| performance | partial: no check-ins, feedback or skills; extension requests never decided | partial: same gaps | partial: eval-methods page is unlinked and probably broken; no calibration edit | partial: question bank can be set but never answered |
| projects | partial: cannot edit or delete own time entries | partial: no overtime flag, Gantt, task lists or deletes | partial: cannot mark overtime | **none**: no screen for statuses, templates, layouts, workflow rules, project settings or client users |
| chat | complete | complete | complete | complete |
| onboarding | joiner (`/join`): cannot see or do `new_joiner` tasks | complete | complete | complete |
| platform | complete except calendar edit | complete | complete except approval delegation | complete. Super admin: the rate-draft workflow has no screen |
| settings | see Tables 4 to 7 | | | |

Sources: `frontend/src/app/routeAccess.ts`, `frontend/src/app/router.tsx`, `frontend/src/app/moduleNav.ts`.

---

## identity

### Table 1: features with no screen

| Table / routes | What it does | Reachable from any screen? | Persona |
|---|---|---|---|
| `POST /companies/{id}/deactivate`, `/reactivate` (`app/modules/identity/router.py:1054,1070`) | Proper, audited company shut-off: sets `is_active`, which is what every request checks (`app/core/dependencies.py:69`) | No | Super admin |
| `POST /companies/me/deactivate` (`router.py:524`) | The owner closes their own company | No | Owner |
| `PUT /companies/{id}` fields `country`, `currency`, `gst_number`, `pan_number` (`schemas.py:425-430`) | Correct the company's tax IDs or country | No. `AdminCompanyUpdateInput` (`frontend/src/modules/identity/api.ts:179-189`) omits them | Super admin |
| `POST /auth/logout-all` (`router.py:264`) | Revoke every session of the signed-in user | No | All |
| `GET /auth/check-username/{username}` (`router.py:408`) | Live check that a username is free | No | Employee (activation) |

Grep proof:

```
grep -rn "logout-all" frontend/src              -> (empty)
grep -rn "check-username" frontend/src          -> (empty)
grep -rn "/deactivate" frontend/src             -> modules/hr/api.ts:287 "/employees/bulk/deactivate" only
```

`/companies/notice-period-defaults` and `/companies/attendance-settings` (`router.py:799-856`) have no caller either. They are old duplicates of `/companies/me/settings`, so nothing is lost.

### Table 2: fields stored but not on a screen

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| Company | `pan_number`, `gst_number`, `country`, `currency` | yes | Set at registration or workspace creation only; super admin sees them but cannot edit | yes (`identity/service.py:1644, 1276`; payroll reads PAN and GST) | gap: enforced, not on screen |
| Company | `status` against `is_active` | both | `status` is on the super-admin form (`frontend/src/modules/platform/pages/DashboardPage.tsx:486-494`); `is_active` is on no screen | `status` blocks only new logins (`identity/repository.py:568`). Refresh and each request check `is_active` (`service.py:704-706`, `dependencies.py:69`) | **WORSE: on screen, half enforced.** See "security" at the end |
| Company | `notice_period_defaults` (`identity/models.py:173`) | yes | no | no; the registry keys replaced it | dead column |
| User | `username` | yes | no | Cannot be used to sign in (`schemas.py:466-469`); only read as a fallback signatory name (`payroll/service.py:6406`) | dead in practice |

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| `/admin` (DashboardPage, AdminDashboardPage) | Super admin | List, approve and edit companies | deactivate and reactivate; edit country, currency, GST, PAN |
| `/settings/company` | Owner | Edit the profile | `POST /companies/me/deactivate` |
| `/settings/security` (`SessionsCard.tsx`) | All | Revoke one session | `POST /auth/logout-all` |

---

## hr

### Table 1: features with no screen

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `employee_addresses`, `_emergency_contacts`, `_skills`, `_education`, `_experience`. Routes `GET/POST/PUT/DELETE /employees/{id}/{section}` (`app/modules/hr/router.py:1087-1158`) | Five profile-section tables | No | Employee, HR |
| `POST /employees/{id}/education\|experience/{entry}/verify\|unverify` (`router.py:1172-1229`) | HR verifies qualifications | No | HR |
| `POST /employees/{id}/probation-decision` (`router.py:1006`) | Confirm, extend or fail probation | No. Only the history card reads | HR |
| `employee_contacts`: `/me/contacts*` (`router.py:1695-1748`) | Extra emails and phones, with verification | No | Employee |
| `PUT /me/privacy` (`router.py:1762`) | Employee's own birthday, anniversary and mobile sharing | No. `MyPrivacyCard` is rendered nowhere, and its call is `PATCH /people/me/privacy` (`frontend/src/modules/hr/api.ts:790`), a route that does not exist | Employee |
| `GET /employees/resignations` (`router.py:483`) | Resignation queue | No. `listResignations` (`api.ts:511`) has no importer | Manager, HR |
| `PUT /assets/{id}` (`asset_router.py:63`) | Edit an asset, or retire it or mark it lost (`status`) | No | HR |
| `POST /assets/assignments/{id}/fnf-override` (`asset_router.py:111`) | **Override the asset recovery amount in F&F (money)** | No. `overrideAssetFnf` (`assetApi.ts:105`) has no importer | HR |
| `PUT /employee-fields/sections` (`router.py:1670`) | Add or rename profile field sections | No | Admin |

Grep proof:

```
grep -rnE "emergency-contacts|/addresses|/education|/experience" frontend/src   -> performance /skills only (EvalMethodsPage.tsx)
grep -rnE 'probation-decision[^s]' frontend/src                                  -> (empty)
grep -rn "contacts" frontend/src                                                 -> (empty)
grep -rn "MyPrivacyCard" frontend/src                                            -> own definition only
grep -rnw "listResignations\|overrideAssetFnf" frontend/src                      -> definitions only
grep -rn "fields/sections" frontend/src                                          -> (empty)
```

### Table 2: fields stored but not on a screen

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| EmployeeCustomField | `mandatory` | yes | yes (`EmployeeFieldsPage.tsx:68-72`) | yes (`hr/service.py:1016-1023`, `5457-5496`) | **WORSE, a blocker.** No screen can send `custom_fields` (`grep -rn "custom_fields\|custom_values" frontend/src` gives empty). Once any active custom field is mandatory, "Add employee" returns 422, and so does onboarding conversion (`onboarding/service.py:1259-1275` sends none) |
| EmployeeCustomFieldValue | all `value_*` | yes | no | n/a | gap: custom fields can be defined but never filled in |
| EmployeeFieldSetting / EmployeeCustomField | `section`, `display_order` | yes | yes (EmployeeFieldsPage only) | Nothing lays the form or the profile out by them | WORSE: on screen, changes nothing |
| Employee | `attendance_pay_mode` (`hr/models.py:337`) | yes | no | **yes, decides pay** (`payroll/service.py:3324-3329`) | **gap: enforced, not on screen (money)** |
| Employee | `designation_id`, `grade_id`, `employment_type_id` | yes | no. The form uses free-text `position` | yes: groups, filters, payroll | gap |
| Employee | `notice_period_days` | yes | yes, but hard-coded: the form defaults to "30" and computes L1/L2/L3 = 30/60/90 itself (`EmployeeFormPage.tsx:67, 727-779`) | The explicit value wins (`hr/service.py:612-613`) | see Table 4: the company notice settings never apply to a screen-created employee |
| Designation | `department_id` | yes | no | no | dead column |
| AssetCategory | `useful_life_months` | yes | yes (`AssetLifecyclePages.tsx:401,433`) | no. Only written (`hr/asset_lifecycle.py:153`); valuation ignores it (`asset_lifecycle.py:74-98`) | **WORSE: on screen, not enforced (asset recovery money)** |
| AssetCategory | `is_active` | yes | yes | no. `resolve_category` accepts an inactive category (`asset_lifecycle.py:172-188`) | WORSE (low) |
| Asset | `status`, `condition`, `warranty_expiry`, `location_id`, `notes` | yes | no edit screen | yes | gap |
| AssetAssignment | `fnf_override_amount`, `_reason` | yes | no | yes | gap: enforced, not on screen (money) |
| Department | `cost_centre` | yes | yes | Read by nothing (`hr/service.py:434,486` only store and echo it) | dead (display only) |

Fields that are fine: Department (name, code, parent, head, deputy, `headcount_limit`, `clearance_function`, `is_active`); Grade; EmploymentTypeOption; groups; clearance checklist; letter and profile-change requests.

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| EmployeeProfilePage `/employees/:id` | HR, manager, employee | Details, exit, F&F, probation history | Five profile sections and verify; probation decision; custom values; designation, grade and type ids; pay mode |
| EmployeeFormPage | HR | Create and edit an employee | `custom_fields`; designation, grade and type ids; `attendance_pay_mode`; it ignores the field layout |
| AssetsPage `/assets` | HR | Register, issue, return | `PUT /assets/{id}`; `fnf-override` |
| `/assets` route rule | Manager | (none) | `routeAccess.ts:101` needs `hr.employees view company`, but issue and return accept `hr.asset_assign operate team` (`asset_router.py:80,92`) |

---

## time_leave

### Table 1: features with no screen

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `POST /leave-types` (`app/modules/time_leave/router.py:935`) | Create a leave type | No. `time_leave/api.ts` has only GET and PUT. Types exist only from the registration preset (`identity/service.py:1305`) | Admin |
| `POST /attendance/export`, `GET .../download` (`router.py:180,196`) | Attendance CSV export | No | HR |
| `GET/PUT/DELETE /attendance/{id}`, `GET /attendance/{id}/regularization` (`router.py:312-443`) | HR edits or deletes an attendance record | No. `regularizeAttendance` (`api.ts:133`) has no importer | HR |
| `GET /attendance-policies/penalties` (`router.py:1190`) | Penalties per employee per month | No | All four |
| `POST /shifts/{id}/assign-department` (`router.py:665`); `PUT /shifts/assignments/{id}` (`router.py:618`); `DELETE /shifts/overrides/{id}` (`router.py:555`) | Department shift assignment; edit or end an assignment; clear a day override | No | HR |

Grep proof:

```
grep -rnF 'attendance/export' frontend/src            -> (empty)
grep -rnF 'assign-department' frontend/src            -> (empty)
grep -rnF 'shifts/assignments' frontend/src           -> (empty)
grep -rnF 'shifts/overrides/' frontend/src            -> (empty)
grep -rnF '/penalties' frontend/src                   -> (empty)
grep -nE 'apiClient\.(post|delete)' frontend/src/modules/time_leave/api.ts | grep leave-types  -> (empty)
```

### Table 2: fields stored but not on a screen

The known leave case is **confirmed, with one correction: the screen exposes 7 fields, not 6.** The form at `LeavePolicyTab.tsx:32-35` covers accrual, year-end action, carry limit, carry expiry, negative limit, sandwich rule and group.

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| LeaveType | `annual_allowance` (`models.py:372`) | yes | no | yes (`time_leave/service.py:3073, 3155`) | gap: enforced, not on screen. **Money** (paid days) |
| LeaveType | `is_paid` (`:380`) | yes | no | yes; feeds LOP (`service.py:3115, 3468`; `repository.py:1177`) | gap. **Money** |
| LeaveType | `is_encashable` (`:381`) | yes | no | yes; F&F encashment (`hr/service.py:2828`) | gap. **Money** |
| LeaveType | `max_consecutive_days`, `requires_approval`, `is_active`, `name`, `code` | yes | no | yes (`service.py:3315, 3364, 3220`) | gap: enforced, not on screen |
| Shift | `margin_before_minutes`, `margin_after_minutes`, `auto_checkout_after_minutes`, `weekend_days` (`models.py:170-177`) | yes | no (`ShiftInput`, `api.ts:194-201`) | yes (`service.py:277-281, 849, 453`) | gap. Per-shift weekend changes working days, so LOP |

Fine: shift name, times, break and allowances; AttendancePolicy, WorkCalendar and Holiday fields (I confirmed the forms send them, but did not trace each one in the service).

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| `/settings/leave-types` (LeavePolicyTab) | Admin | Edit 7 fields of an existing type | Create, rename, deactivate; the 5 fields above |
| `/shifts` | HR | Create, edit, assign to one person | Margins, auto checkout, per-shift weekend, department assign, edit or end an assignment |
| `/settings/shift-roster` | HR | Rotations, day overrides | Clear an override |
| `/attendance` | HR | Regularization approvals | Export; edit or delete a record |

---

## payroll

### Table 1: features with no screen

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `payroll_lop_reversals`: `GET/POST /payroll/lop-reversals` (`payrun_steps_router.py:64,78`) | Give back LOP days from a closed month | No. **Also dead:** no pay-run code reads `reversed_days` | HR. **Money** |
| `POST /payroll/bonuses` (`payrun_steps_router.py:117`) | Plan a bonus | No (the step screen only acts on existing rows) | HR. **Money** |
| `POST /payroll/recoveries` (`payrun_steps_router.py:177`) | Deduction in instalments | No (created only by the asset flow) | HR. **Money** |
| `employee_pf_settings`: `GET/PUT /payroll/employees/{id}/pf-settings` (`router.py:2193,2206`) | Per-employee PF exempt and PF wage rule; the run uses it (`payroll/service.py:2719`) | No | HR. **Money** |
| `PUT /payroll/pt-slabs`, `POST /payroll/tax-slabs` (`router.py:508,539`) | Edit PT slabs; add income-tax slabs for a new tax year | No. The platform page lists slabs and is hard-coded to `"2026-2027","new"` (`PlatformStatutoryPage.tsx:315`) | Super admin. **Money**: a new tax year must be loaded before 1 April, and today that is possible only by seed or API |
| Tax worksheet, annual earnings and salary certificate for one employee (`router.py:1440-1586`) | HR views an employee's tax documents | No (functions exist, unused) | HR |
| `GET /payroll/statutory-ids/me` (`router.py:2149`) | Own UAN, PF and ESI numbers | No | Employee |
| `POST /payroll/runs/{id}/payments` (`router.py:1124`) | Old per-line "mark paid" | No. Replaced by payment batches, **but it is the only path that sends "Salary disbursed"** (see the notes) | HR |

Grep proof:

```
grep -rnF 'lop-reversals' frontend/src         -> (empty)
grep -rnF 'pf-settings' frontend/src           -> (empty)
grep -rnF '/payroll/recoveries`, ' frontend/src -> (empty)
grep -rnwE 'listBonuses|listRecoveries|getEmployeeTaxWorksheet|getEmployeeSalaryCertificate|getMyStatutoryIds' frontend/src | grep -vE 'api\.ts|api/'  -> (empty)
```

### Table 2: fields stored but not on a screen

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| PayrollLopSummary | `lop_adjustment_days`, `final_lop_days` | yes | **yes** ("Admin can override LOP days", `PayrunSubStepRecords.tsx:70-76, 379-394`) | **no.** The run takes LOP from attendance (`payroll/service.py:2775-2780`); `final_lop_days` is only written (`payrun_steps_service.py:162-187`) and displayed (`:1030`) | **WORSE: on screen, not enforced. Money** |
| PayrollLopReversal | `reversed_days` | yes | no | no | dead column. Money |
| StatutoryConfig | `pf_employer_in_ctc`, `pf_edli_in_ctc`, `pf_prorate_ceiling` | yes | no (not in `STATUTORY_EDITABLE`, `PayrollSetupPage.tsx:65-78`) | yes (`service.py:1073, 2671`; `payslip_engine.py:627`) | gap. **Money** |
| StatutoryConfig | `payslip_release`, `statutory_due_days` | yes | no | yes (`service.py:4632`; `payroll_dashboard_service.py:232`) | gap |
| SalaryComponent | `pf_below_ceiling_only` | yes | no (`PayrollSetupPage.tsx:1007-1013`) | yes (`payslip_engine.py:336`) | gap. **Money (PF wage)** |
| EmployeePfSettings | `pf_exempt`, `pf_wage_rule` | yes | no | yes | gap. **Money** |

Fine: salary structures, the other component fields, employee salary, overtime policy, statutory overrides, holds, document templates.

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| `/payroll/run`, step records | HR | LOP override (ignored), bonus actions | Create an LOP reversal, a bonus or a recovery |
| `/payroll/setup`, statutory section | Admin, HR | 12 statutory fields | The 5 statutory fields and 1 component field above |
| EmployeeProfilePage, payroll cards | HR | Salary, bank, statutory IDs | PF settings; that employee's tax documents |
| `/admin/statutory` | Super admin | Add or delete rates; read-only slabs for one year | Edit PT slabs; add a new tax year |

---

## performance

### Table 1: features with no screen

**Continuous reviews are confirmed: zero frontend files reach them.**

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `continuous_review_programs`, `_checkins`, `_extensions`: 11 routes under `/performance/continuous-reviews` (`app/modules/performance/continuous_router.py:24-157`) | Recurring check-ins: self review, reviewer response, publish, extensions | **No** | HR, employee, manager |
| `performance_library_tags`: 5 routes `/performance/libraries/*` (`library_router.py`) | KRA, skill and competency library | No. The only caller is `PerformanceLibrary.tsx`, which nothing imports | HR |
| `performance_employee_skills`, `skill_upgrade_requests`, `skill_level_history`: 6 routes `/performance/skills/*` (`skills_router.py`) | Skill levels and upgrade approval | No | Employee, manager, HR |
| `performance_feedbacks`: `POST /performance/feedback`, `GET /feedback/employee/{id}` (`methods_router.py`) | Continuous and anonymous feedback | No | All |
| `appraisal_review_extensions`: `POST /performance/review-extensions/*` | Request and decide an appraisal extension | No | Employee, HR |
| `potential_bands`: `GET/PUT /performance/potential-bands`; `DELETE /kras\|skills\|competencies/{id}` | Nine-box bands; remove catalogue items | No | HR |
| `PUT /appraisal-cycles/{id}/normalization/{employee_id}` | Calibrate a final rating | No (GET only, `cycleRun.ts:470`) | HR |
| `POST /raters/{id}/decline`; `PUT/DELETE /multi-rater-types/{id}`; `POST /templates/{id}/calculate-score` | Rater declines; edit or remove a rater type; preview a score | No | Rater, HR |
| Legacy `POST /performance/cycles`, `GET/POST /cycles/{id}/answers` | Answer the question bank | No (only `tests/AppraisalJourney.test.tsx`) | Employee |

Grep proof:

```
grep -rn 'continuous-reviews' frontend/src             -> (empty)
grep -rn 'PerformanceLibrary' frontend/src             -> its own definition only
grep -rn 'skills/assign\|/upgrade\|/downgrade' frontend/src -> (empty)
grep -rn 'performance/feedback\|review-extensions\|potential-bands\|normalization/' frontend/src -> (empty)
```

### Table 2: fields stored but not on a screen

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| ContinuousReviewProgram | `rating_scale_max` (`models.py:849`) | yes | no | no. The schema caps at a fixed `le=10` (`continuous_schemas.py:60,75`) | dead column |
| ContinuousReviewProgram | `self_review_enabled` (`:843`) | yes | no | no (`continuous_service.py:186-207` never reads it) | dead column |
| ContinuousReviewProgram | `publish_enabled`, `frequency`, `custom_interval_days` | yes | no | yes (`:242`, `:113-115`). No job generates check-ins; only a manual call does | gap |
| ContinuousReviewProgram | `is_active` | yes | no | no; no update route | dead |
| ContinuousReviewCheckIn | `deadline` | yes | no | Not checked on submit; used only for extensions (`:263`) | dead in practice |
| PerformanceCycle | `rating_lock` | yes | yes (`CycleStepEditor.tsx:634`) | no. Only saved and returned (`cycle_service.py:108, 619, 744`) | **WORSE** |
| PerformanceCycle / AppraisalTemplate | `publish_mode` "Automatically" | yes | yes (`CycleStepEditor.tsx:631`) | no. `publish()` ignores it and no job exists (`cycle_service.py:2205-2215`) | **WORSE** |
| AppraisalTemplate | `multi_rater_add_reportees_default`, `restrict_editing_final_rating`, `allow_employee_feedback` | yes | yes (`TemplateWizard.tsx:384,465,544`) | no. Found nowhere outside models and schemas | **WORSE** (all three) |
| AppraisalTemplate | `publish_outcomes` | yes | no | no | dead |
| PerformanceCycle (legacy) | `self_review_deadline`, `manager_review_deadline` | yes | read-only | Validated on input, never compared with today | dead |
| CycleHike | `hike_percent`, `new_ctc` | yes | yes | yes. **Note:** the hike budget is a calculator only; `approve_hikes` (`cycle_service.py:1244+`) checks no total, so approved hikes can exceed the budget | ok, with a money note |

Fine: all other template and cycle fields (snapshot read at `cycle_service.py:255-320`, 1335-2041).

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| `/performance/eval-methods` (EvalMethodsPage) | HR | KRAs, skills, competencies, nine-box | **Probably broken.** It calls `apiClient.get("/api/v1/performance/kras")` (`EvalMethodsPage.tsx:16-26`), but `baseURL` already ends in `/api/v1` (`app/api-client.ts:29-36`), which gives `/api/v1/api/v1/...`. It is also not linked from any nav. Not run, so not confirmed at runtime |
| Self appraisal; cycle detail | Employee, HR | "Request an extension" sets `CycleMember.extension_requested_at` (`cycle_service.py:1847-1859`) | No route grants or declines it. The real extension table (`appraisal_review_extensions`) has no screen |
| Cycle detail, normalization step | HR | Shows the table | PUT normalization |
| AppraisalTemplatesPage | HR | Create rater types | Edit or delete them |

---

## projects

### Table 1: features with no screen

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `project_layouts`, `project_templates`: `/projects/layouts`, `/projects/templates` (`core_router.py`) | Field layouts, project templates | No, and the backend never applies them | Admin |
| `task_lists`, subtasks, `/tasks/{id}/timeline` | Task lists, subtasks, recurrence | No (`projectsCoreApi.ts:38-47` are never called) | Manager |
| `GET/PUT /projects/settings`; `POST/DELETE /projects/statuses` | Module settings, custom statuses | No | Admin |
| `task_dependencies`, `project_baselines`, `project_workflow_rules`: `/{id}/gantt`, `/dependencies`, `/baselines`, `/workflow-rules` (`gantt_router.py`) | Gantt, baselines, automation | No. **Workflow rules are never executed** (`gantt_service.py:258,274`) | Manager, admin |
| `client_users`, `client_project_access`: `/client-users*` | Create a client and grant project access | No. No list route either | Admin |
| `POST /time/timer/start`, `/time/weekly-grid`, `/copy-previous`, `/utilization/rebalance`, `/projects/issues` | Server timer start, grid entry | No (`projectsTimeApi.ts:90-141` never called) | Employee, manager |
| `DELETE` project, task, milestone and time-entry; `PUT /time-entries/{id}`; comment edit and delete; task reorder | Edit and delete | No (`deleteProject`, `deleteTask`, `deleteMilestone`, `deleteTimeEntry` unused) | All |

Grep proof:

```
grep -rn 'projects/templates\|gantt\|dependencies\|baselines\|workflow-rules\|client-users' frontend/src -> (empty)
```

### Table 2: fields stored but not on a screen

| Model | Field | Stored? | On a screen? | Enforced? | State |
|---|---|---|---|---|---|
| TimeEntry | `is_overtime` | yes | no | **yes, payroll pays it** (`app/modules/payroll/repository.py:1840-1853`) | **gap: enforced, not on screen (money)** |
| TimeEntry | `overtime_amount`, `overtime_multiplier` | yes | no | Computed on approval with no `quantize` (`projects/service.py:1891-1905`); read by nothing outside projects | dead money figure |
| Task | `is_external` | yes | no | yes. The client portal shows only external tasks (`client_portal_service.py:175`) | gap: clients always see zero tasks |
| Task | `recurrence_rule`; ProjectStatus `is_retired`, `is_default`, `color`, `position`; ClientProjectAccess `modules_json`; ClientUser `portal_enabled`, `is_active`; TaskDependency `lag_days` | yes | no | yes | gap |
| Project | `visibility`, `is_strict`, `is_external`; ProjectStatus `is_closed`; TaskDependency `dependency_type`; ProjectWorkflowRule (all) | yes | no | no | dead columns |

Fine: budget, client, estimates, billable flag, member rates (budget and rates are hidden server-side, `projects/service.py:234,304,590`).

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| ProjectsListPage, ProjectDetailPage | All | Create and edit projects, tasks, milestones, members | Every delete; comment edit; reorder; subtasks; Gantt |
| TimesheetsPage | Employee, manager | Log and approve time | Edit or delete an entry; mark overtime. Uses a browser-only localStorage timer (`app/timer-context.tsx:57-70`), not the server timer |
| `/projects/time` | Employee, manager | Pause, resume and stop the server timer; read-only grid | Start the timer, save the grid, copy last week, rebalance. Not linked from any nav |
| `/projects/client-portal` | Client | Read-only portal | Unusable: no screen creates client users or marks tasks external |

---

## chat

- **Table 1:** none found. All 17 routes are reached.
- **Table 2:** `ChatMember.last_read_at` (`chat/models.py:52`) and `ChatMention.read_at` (`:104`) are never written. Both are dead columns. `ChatRead.last_read_at` is the live copy (Table 5).
- **Table 3:** none found.
- **No way back:** a group chat cannot be renamed or deleted. There is no route for either.

## onboarding

- **Table 1:** none found. All 33 routes are reached.
- **Table 2:** `OnboardingTaskTemplate.owner_role` = `new_joiner` / `admin` is on screen (OnboardingTasksPage) but **not enforced**. `_may_complete` (`onboarding/service.py:623-630`) lets only HR, or the manager on a manager task, complete a task. The joiner has no task view, and `admin` behaves like `hr`. **WORSE.**
- **Table 3:** none found. Conversion breaks when a custom field is mandatory (see hr).

## platform

### Table 1: features with no screen

| Table / routes | What it does | Reachable? | Persona |
|---|---|---|---|
| `rate_sources`, `rate_change_drafts`: `/platform/rate-sources*`, `/platform/rate-drafts*` incl. verify, approve and reject (`app/modules/platform/router.py:966-1097`) | Controlled statutory rate changes: the daily job opens drafts; only an approved draft changes a live PF, ESI, PT or tax rate | **No.** `/admin/health` shows only a count (`PlatformHealthPage.tsx:51`) | Super admin. **Money** |
| `approval_delegations` (`platform/models.py:584`), `platform/delegation.py` | Approver delegation | **No route at all.** The service is async in a sync codebase, imported only by a unit test, and never consulted when approvals are decided | Manager, HR |
| `GET /platform/payroll-stats` | Old duplicate of `/platform/stats/payroll` | No | none |

Grep proof:

```
grep -rn "rate-drafts\|rate-sources\|delegations\|payroll-stats" frontend/src -> (empty)
```

### Table 2: fields stored but not on a screen

| Model | Field | State |
|---|---|---|
| Announcement | `expires_at` | gap: enforced (`platform/repository.py:783`), not on screen (`PostAnnouncementPage.tsx:61-66`) |
| RateSource, RateChangeDraft | all | gap: enforced, not on screen |
| ApprovalDelegation | all | dead table |

### Table 3: partial screens

| Screen | Persona | What it does | API it does not use |
|---|---|---|---|
| `/admin/statutory` | Super admin | Writes live statutory rates directly | The verify-then-approve draft path. The only screen bypasses the controlled flow |
| Calendar (`CalendarView.tsx`) | All | Create and delete events | `PATCH /calendar-events/{id}` (`updateCalendarEvent`, `platform/api.ts:710`, unused) |

## settings (frontend module)

The settings screens are covered by Tables 4 to 7 below. Every page under `frontend/src/modules/settings/pages` is imported; no orphan page was found.

---

## Table 4: settings that change nothing (all 174 catalogue keys)

### Method

1. Each key was searched as an exact quoted string in `app/` (excluding the catalogue).
2. Then the generic readers were checked:
   - `f"payroll.gate_{key}"` (`payroll/service.py:1976`);
   - `f"hr.notice_period_days_{level.lower()}"` (`identity/service.py:2582`);
   - `f"chat.{verb}_window_minutes"` (`chat/service.py:613`);
   - `f"data.mask_{kind}_visible"` (`platform/service.py:3128`);
   - `PAYSLIP_TEMPLATE_PREFIX + key` (`payroll/service.py:7303, 7370`).
3. Every hit was opened to confirm it is a read of the setting, not a column or a permission with the same prefix.
4. One trap was found that a key search alone misses: `ProjectTimeService._get_setting` (`app/modules/projects/time_service.py:126-128`) returns **`SETTINGS[key].default`**, the catalogue default, and never the company's value.

### Display

Every key is displayed by the generic settings box page, so "On a screen?" is yes for all rows below. The performance keys are also listed by `CompanyLocalePage.tsx:176-184`, and the timesheet keys by `engine/boxes.ts`.

| Setting key | On a screen? | Read by backend? | What a company thinks it does |
|---|---|---|---|
| `performance.self_review_mandatory`, `continuous_review_period`, `continuous_review_publish`, `rating_scale_max`, `weights_must_total_100`, `goal_approval`, `employee_may_tag_kra`, `skill_upgrade_approval`, `reviewer_levels_max`, `anonymity_allowed`, `feedback_reach`, `normalization_on`, `calibration_by`, `final_rating_visible` (**14**) | yes | **no**. The performance module reads no setting at all | Shapes reviews, goals, calibration and visibility |
| `timesheet.min_granularity_minutes`, `max_hours_per_day`, `max_hours_per_week`, `timer_idle_limit_minutes`, `second_start_behavior`, `billable_by_default`, `utilization_optimal_min_pct`, `utilization_optimal_max_pct` (8) | yes | **Only the catalogue default** (`time_service.py:126-128`, used at 157-501) | Limits daily and weekly hours, rounds time, stops idle timers. A saved value is ignored |
| `timesheet.entry_frequency`, `allow_future_dates`, `edit_lookback_days`, `mandatory_description`, `approval_chain`, `approval_escalation_days`, `overtime_from_timesheet`, `reminder_schedule`, `auto_lock_after_days` (9) | yes | **no** | Entry rules, approval chain, reminders, locking. `overtime_from_timesheet` implies pay |
| `profile.photo_updated_by`, `profile.photo_needs_approval` | yes (box People) | **no**, and **no profile-photo feature exists** (no photo route in `hr/router.py`) | Who changes a photo |
| `profile.self_editable_fields` | yes | Only echoed in the `GET /me/contacts` response (`hr/contacts_service.py:107`), which has no screen; nothing enforces it | Which profile fields employees may edit |
| `privacy.search_by_mobile` | yes | **no** | Whether people can be found by mobile number |
| `privacy.mobile_number` | yes | Only echoed (`contacts_service.py:111`); no phone display checks it or `share_mobile` | Hide or show mobile numbers. All three choices behave the same |
| `nav.company_customisation`, `nav.personal_customisation` | yes (box Organization > Locale) | **no**. The frontend parse helpers (`app/navCustomisation.ts`) and `NAV_SETTINGS_KEYS` (`settings/engine/surfaces.ts:3`) are never called | Rename or hide menu items; personal pins |
| `hr.notice_period_days_l1/l2/l3` | yes | Read (`hr/service.py:925`), but the employee form always sends an explicit value ("30" default, hard-coded 30/60/90/15, `EmployeeFormPage.tsx:67, 727-779`), and an explicit value wins (`hr/service.py:612`) | Default notice per level. **It never applies to an employee created from the screen**; only API, import or conversion paths that omit the value would use it (not traced) |

**Overrides that change nothing.** These settings take a per-person or per-department override, but the code ignores it:

| Setting | Override saved for | What the code reads |
|---|---|---|
| `attendance.half_day_hours_threshold` | person, group, department, location, type | Company value only (`time_leave/service.py:783, 876, 1008, 1264` via the company snapshot). Overrides are ignored for half-day status, which feeds pay |
| `locale.timezone` | person, location | The company "today" uses the company value only (`app/core/timezone.py:18`). The override is honoured only for quiet hours (`platform/service.py:536`) |
| `attendance.full_day_hours` | all five | Payroll and attendance honour the override. Project hourly-cost proration uses the company value (`projects/service.py:77-86`) |
| `attendance.pay_mode` | all five | An override loses whenever `Employee.attendance_pay_mode` is set (Table 5) |

**Settings that work but govern a feature with no screen:** `profile.self_edit_contacts`, `profile.max_personal_emails`, `profile.max_phones` (the contacts feature, hr Table 1); `privacy.birthday`, `privacy.work_anniversary` (the per-employee choice has no screen, Table 6).

**Confirmed read and working: the other 128 keys (174 minus the 41 above and the 5 that govern unreachable features).** Evidence (reader file):
- `locale.*` (date, name, number, week start, currency): `app/core/locale.py`, `identity/service.py:920-924`.
- `attendance.*`: payroll and time_leave services, `value_for`.
- `leave.*`: `time_leave/service.py:2521` and the leave-year column.
- `hr.department_*`, `org_chart.*`, `hr.duplicate_*`, `hr.employee_code_*`, `hr.exit_*`, `hr.profile_fields_needing_approval`: `hr/service.py`.
- `payroll.*` incl. the ten `payroll.gate_*`: `payroll/service.py`, `payrun_steps_service.py`, `payment_batch_service.py`, `payslip_release_service.py`.
- `payroll.payslip_template` and the 24 `payslip_template.*`: `payroll/service.py:7295-7480`.
- `onboarding.*` (all 17): `onboarding/service.py:221-1633`, `hr/service.py:2540-2549`, `workers/tasks/hr.py:346`. `default_invite_timing` is applied as the invite dialog's default (`InviteDialog.tsx:48`).
- `assets.*`: `hr/asset_lifecycle.py`.
- `notifications.*`: `platform/service.py:532-546`, `workers/tasks/platform.py:187`.
- `documents.*`: `hr/service.py:4286`.
- `chat.*`: `chat/service.py`.
- `security.*`: `identity/service.py:352-360, 3821`.
- `data.mask_*`: `platform/service.py:3128`.

---

## Table 5: one idea stored in two places

| The idea | Company setting | Model column | Which one wins? |
|---|---|---|---|
| Rating scale | `performance.rating_scale_max` | `ContinuousReviewProgram.rating_scale_max`; legacy `PerformanceCycle.rating_scale`; template rating bands | **Neither the setting nor the continuous-program column.** A fixed schema cap `le=10` decides (`continuous_schemas.py:60,75`). Legacy cycles use their own column |
| Self review | `performance.self_review_mandatory` | `ContinuousReviewProgram.self_review_enabled`; `PerformanceCycle.self_review_enabled` | Setting ignored; continuous column ignored; only the legacy cycle column is enforced (`performance/service.py:101-119`) |
| Continuous publish | `performance.continuous_review_publish` | `ContinuousReviewProgram.publish_enabled` | Column wins (`continuous_service.py:242`); setting ignored |
| Check-in frequency | `performance.continuous_review_period` | `ContinuousReviewProgram.frequency` | Column wins, and only on a manual "generate"; setting ignored |
| Anonymity, calibration, reviewer depth, weights, final-rating visibility | `performance.anonymity_allowed`, `normalization_on`, `calibration_by`, `reviewer_levels_max`, `weights_must_total_100`, `final_rating_visible` | `PerformanceCycle.anonymity_allowed`; template normalization, reviewer levels, weights, `hide_score_*` and publish mode | Cycle and template columns win; every setting is ignored |
| Attendance pay mode (**money**) | `attendance.pay_mode` plus per-person overrides | `Employee.attendance_pay_mode` (`hr/models.py:337`) | **Column wins over everything**, including a per-person settings override (`payroll/service.py:3324-3329`; `identity/models.py:330-342`). The column has no screen, so a value set by API or seed silently beats what HR sees in Settings |
| Notice period | `hr.notice_period_days_l1..3` plus overrides | `Employee.notice_period_days`; dead `Company.notice_period_defaults` | The employee column wins; the screen always fills it (Table 4) |
| Weekly off days | `attendance.weekend_days` plus location override | `WorkCalendar.weekend_days` (per location); `Shift.weekend_days` | Shift beats location calendar beats setting (`time_leave/service.py:416-421, 465-489`). A **location override of the setting loses to that location's work calendar**, and the overrides screen does not say so |
| Running timer | (none) | Browser localStorage timer (`app/timer-context.tsx:57-70`) and server `RunningTimer` | Two independent timers; TimesheetsPage uses the browser one |
| Member hourly rate (money) | (none) | `ProjectMember.hourly_rate` and `ProjectMemberRate` | Written together (`projects/service.py:853-860`); payroll reads dated rates |
| Appraisal extension | (none) | `CycleMember.extension_requested_at` and the `appraisal_review_extensions` table | Neither decides anything; the screen writes the first, the decide route uses the second |
| Chat read position | (none) | `ChatMember.last_read_at` and `ChatRead.last_read_at` | `ChatRead` wins; the other is never written |
| Company active | (none) | `Company.status` and `Company.is_active` | `is_active` gates sessions; the super-admin screen edits only `status` |
| Statutory rate change | (none) | Direct `statutory_rates` writes and `rate_change_drafts` | Two paths to one table; the screen uses the uncontrolled one |

---

## Table 6: settings that promise a choice nobody can make

| Setting | Option offered | Where that choice would be stored | Where the person would set it | Does it exist? |
|---|---|---|---|---|
| `privacy.birthday`, `privacy.work_anniversary` | "Each employee chooses" | `Employee.share_birthday` / `share_anniversary` (`hr/models.py:281-282`), read by `celebrations()` (`contacts_service.py:327-335`) | `PUT /me/privacy` (`hr/router.py:1762`) | **Field and route yes; screen no.** `MyPrivacyCard` is never rendered, and it calls `PATCH /people/me/privacy` (`hr/api.ts:790`), which does not exist. The fields default to `True`, so today this behaves exactly like "Shown" |
| `privacy.mobile_number` | "Each employee chooses" (and Hidden / Shown) | `Employee.share_mobile` | Same route | Field yes, screen no, **and nothing reads either the setting or the field.** All three choices do the same thing |
| `profile.photo_updated_by` | "Employee" | (none) | (none) | **No photo feature exists at all** |
| `profile.self_edit_contacts` | "Direct" / "With approval" | `employee_contacts` | `/me/contacts*` | Backend yes, screen no |
| `nav.personal_customisation` | per-person pins and order (override scope `employee`) | A settings override row | The overrides drawer, needing `company.profile` configure | No employee can set their own; by default nobody can (Table 7); nothing reads it |
| `notifications.quiet_hours_*` | per-person quiet hours (override scope `employee`) | A settings override row; read per person (`platform/service.py:532-546`) | Only HR or the owner, via the overrides drawer | The lower control exists only for HR. An employee cannot set their own quiet hours. My Settings lists the notifications box (`surfaces.ts`), but an employee has no view on `platform.notifications_config`, so it shows them nothing |
| `performance.goal_approval` ("Manager", "HR"), `calibration_by` ("HR"), `final_rating_visible` ("After manager"), `feedback_reach` ("Department") | Delegates to a role or level | (none) | (none) | Dead settings (Table 4): the choice does nothing |
| `timesheet.approval_chain` ("Manager" / "Project manager") | Delegates approval | (none) | (none) | Dead |
| `onboarding.document_verifier` ("HR or the manager"), `onboarding.buddy_rule` ("HR picks"), `onboarding.manager_task_fallback` | Delegates | Service rules; candidate buddy field | Candidate form | **Exists and enforced** (`onboarding/service.py:390, 536, 595, 1280`) |
| Every `overridable` setting (department, location, type, group scopes) | Per-scope value | `company_setting_overrides` | OverridesDrawer (`settings/engine/OverridesDrawer.tsx`) | Exists. But see Table 4 for overrides the code ignores |

---

## Table 7: who may change each setting, and who wins

Rows are grouped by the permission that guards the setting (`SettingSpec.permission` and `change_level`, `app/core/settings_catalogue.py:64-66`). Every setting in a group behaves the same.

Two facts frame the table:
- Changing a setting needs that level at **company** scope (`identity/service.py:2830-2840`).
- The owner's own column is **fixed at the catalogue default** and cannot be raised by anyone ("The owner role's permissions are fixed", `identity/service.py` PermissionMatrixService).

"Default changers" was computed from `app/core/permission_catalogue.py`.

| Setting group (count) | Who may change it (default) | Lower level that can also set it | Which wins | Is that enforced? |
|---|---|---|---|---|
| `timesheet.*` (17), `projects.projects:configure` | **Nobody.** Owner and HR hold at most operate | none | n/a | Moot: the values are ignored anyway (Table 4) |
| `profile.*` (6), `privacy.*` (4), `hr.employees:configure` | **Nobody** | Employee via `share_*` (no screen) | The company rule wins. "Hidden" or "Shown" overrides the employee's flag; only "Each employee chooses" consults it (`contacts_service.py:327-335`). A **rule**, not a floor | Yes for birthday and anniversary; not for mobile |
| `nav.*` (2), `company.profile:configure` | **Nobody** | Employee override (scope `employee`) | Unclear: nothing reads it | No |
| `performance.goal_approval`, `employee_may_tag_kra` (`performance.goals:configure`); `continuous_review_publish`, `final_rating_visible` (`performance.publish:configure`) | **Nobody** | Program and cycle columns | Columns (Table 5) | Settings dead |
| Other `performance.*` (10) | Owner, HR | Cycle and template columns | Columns | Settings dead |
| `locale.*` (6), `company.profile:operate` | Owner, HR | `locale.timezone`: person or location override | The override wins only for quiet hours; the company value wins for "today" | Partly: inconsistent |
| `attendance.*` (5), `company.attendance_settings:configure` | Owner, HR | Overrides at all five scopes; `Employee.attendance_pay_mode`; shift and calendar weekly offs | Most specific override wins (`app/core/settings_resolver.py:1-13`, a **rule**). The employee column beats pay-mode overrides. Shift > location calendar > setting for weekends | Yes, except half-day threshold overrides (ignored) and timezone |
| `hr.notice_period_days_*` (3), `company.notice_period:configure` | Owner, HR | Department, location and type overrides; `Employee.notice_period_days` | The explicit employee value wins | Yes, but the screen always sends one |
| `hr.employees:operate` (14: codes, exit reasons, duplicates, chat) | Owner, HR | `hr.employee_code_prefix` location and type overrides | Override wins | Yes |
| `hr.departments:configure` (6) | Owner, HR | none | n/a | Yes |
| `hr.onboarding_setup:configure` (17) | Owner, HR | `invite_template`, `probation_months` by department, location, type | Override wins (`onboarding/service.py:161`) | Yes |
| `payroll.runs:operate` (15: pay day, cut-off, LOP correction, ten run gates) | Owner, HR | none | n/a | Yes. **Note:** these pay-affecting rules need only `operate`, the same level that runs payroll, so whoever may run payroll may also switch off its safety gates |
| `payroll.runs:configure` (5), `payroll.structures` (2) | Owner, HR | none | n/a | Yes |
| `payroll.documents:configure` (32) | Owner, HR | `payroll.payslip_template` by location, department, type | Override wins (`payroll/service.py:7480`) | Yes |
| `hr.asset_damage_recovery:configure` (3), `hr.asset_assign:configure` (1) | **Owner only.** HR cannot even view them | none | n/a | Yes. **Note:** HR runs asset recovery but cannot see the recovery % that charges employees |
| `company.permissions:configure` (11: security, data masking) | Owner only | `data.mask_*` is a product floor: a company may hide more, never less | A **floor** (by design, catalogue description) | Yes |
| `platform.notifications_config:configure` (5) | Owner, HR | Quiet hours per employee, department, location | Override wins | Yes, but employees cannot set their own (Table 6) |
| `platform.templates:configure` (4), `time_leave.*` (2) | Owner, HR | none | n/a | Yes |

### For the owner to decide once, as a policy

These are the places where the code's "who wins" is unclear or accidental:

1. **Floor or rule for personal privacy.** Today it is a rule (the company overrides the employee).
2. **Should an employee set their own quiet hours and menu pins?** Today only HR can, or nobody.
3. **Pay mode: employee column or settings override?** Today there are two mechanisms, and the hidden column wins.
4. **Notice period: should the form fill the value, or leave it to company defaults?**
5. **Location weekly offs: setting override or work calendar?**
6. **Timezone: should the person or location override apply everywhere, or only to quiet hours?**
7. **33 settings no role can change by default.** Should the owner hold configure on `hr.employees`, `projects.projects`, `performance.goals`, `performance.publish` and `company.profile`?
8. **Should payroll safety gates need a higher level than running payroll?**

---

## Also worth reporting

### Security first

- **Continuous reviews have no row-level checks.** `submit_self_review` (`app/modules/performance/continuous_service.py:186-207`) never compares the caller with `checkin.employee_id`. The list, get and reviewer-response paths do not check ownership either; the only `employee_for_user` lookups are at `:265` and `:306` (extensions).
  - The routes need only `performance.reviews` at **own** or **team** scope (`continuous_router.py:70-139`).
  - So any employee can read every check-in in the company and submit a self review on someone else's check-in.
  - No screen calls these routes, but the API accepts the calls.
- **Super-admin company edit, `PUT /companies/{id}`** (`identity/service.py:1636-1650`):
  - it writes **no audit entry**;
  - it lets the `status` dropdown jump `pending` to `active`, skipping the approval steps (`service.py:1269-1300`);
  - "suspended" does not end signed-in sessions, because sessions check `is_active`.
- **Client-portal grants are not audited.** `client_portal_service.py` makes 0 audit calls: creating a client user and granting an outside person project access leave no record.
- **Frontend enforcing a rule the backend does not:** only minor cases were found. The UI hides inactive asset categories, but the API accepts them (`AssetsPage.tsx:149` against `asset_lifecycle.py:172-188`). Chat windows, budget hiding and the notice-period leave block are enforced server-side. This was a spot check, not a full sweep of every form.

### Notifications never sent

- **Salary disbursed.** Paying through payment batches (`payroll/payment_batch_service.py:420`) sends no "Salary disbursed". Only the screen-less `record_payments` sends it (`payroll/service.py:4027, 4113`).
- **Manual payslip release** sends no notice (`payslip_release_service.py:195-229`).
- **Asset damage charge** creates a payroll deduction with no notice to the employee (`hr/asset_lifecycle.py:526`).
- **Resignation** submitted, approved or terminated: no event exists.
- **Support ticket** replies and status changes do not tell the person who raised it (`platform/support_service.py:517-564`).
- **Performance:** cycle start, form returned, extension request, hike approval, feedback received and skill decision all send nothing (`cycle_service.py`, `continuous_service.py`, `methods_service.py`, `skills_service.py` have 0 notify calls).
- **Dead-end links:**
  - Rate-draft notices link to `/platform/rate-drafts/{id}` (`platform/service.py:1540-1547`), a page that does not exist.
  - `probation_due_soon` sends HR to a profile with no way to decide (`workers/tasks/hr.py:383`).

### Create with no way back

- Leave types (cannot deactivate).
- Assets (no edit or retire).
- Continuous programs.
- Multi-rater types.
- Appraisal extension requests (never decided).
- Projects, tasks, milestones and time entries (delete routes exist, no screen).
- Chat groups.
- Client users.
- Workflow rules, layouts, templates.
- Calendar events and announcements (no edit).
- Shift day overrides (cannot be cleared).

### Background jobs

No defined job is unscheduled. Every task in `app/workers/tasks/*.py` is in `beat_schedule` (`app/workers/celery_app.py:52-117`) or queued on demand.

Three features imply a job that does not exist:
- the cycle "publish automatically" mode;
- continuous-program `frequency`;
- `timesheet.reminder_schedule` and `auto_lock_after_days`.

---

## Could not check, and why

- **Every screen visually.** I had no browser, and the running dev server serves package 22, not `main`. All rows are not visually checked.
- **Runtime behaviour** (EvalMethodsPage double `/api/v1`, the mandatory custom field 422, the privacy PATCH 404). Read from code only; nothing was run, because no tests and no server were allowed.
- **Whether `hr.notice_period_days_*` applies through import or onboarding conversion.** Those paths were not traced.
- **AttendancePolicy, WorkCalendar and Holiday fields.** The forms were confirmed to send them; the service reads were not traced field by field.
- **File-type custom fields:** no upload path was found, but `_parse` for that type was not fully traced.
- **Package 22 may change these findings.** It is being built now and changes `payroll/attendance_resolver.py` and `hr/contacts_service.py`. The LOP override and privacy findings should be re-checked after it merges.

---

## Ranked findings, worst first

Money and security come first, regardless of size.

| # | Gap | Module | Persona | Size | Why it matters |
|---|---|---|---|---|---|
| 1 | The LOP override on the pay-run screen is saved and never used | payroll | HR | field | HR "corrects" an employee's loss-of-pay days, sees it saved, and the employee is still paid on the uncorrected days |
| 2 | Continuous-review routes have no ownership checks | performance | employee | feature | Any employee can read every check-in and submit reviews on others' check-ins through the API |
| 3 | LOP reversals cannot be created, and the run ignores them anyway | payroll | HR | feature | LOP wrongly taken in a closed month can never be paid back through payroll |
| 4 | Statutory rate-draft workflow has no screen; the only screen writes live rates directly; no screen adds a new tax year's slabs | platform / payroll | super admin | feature | Statutory rates change without the verify-and-approve control, and a new tax year needs a developer before 1 April |
| 5 | `Employee.attendance_pay_mode` decides pay, has no screen, and beats the settings override | hr / payroll | HR | field | A hidden per-person value overrides what HR sets in Settings, and nobody can see or change it |
| 6 | PF settings per employee, three statutory PF flags, and the component "PF below ceiling only" flag have no screen | payroll | HR, admin | field | PF contributions cannot be configured per person or per company beyond the defaults |
| 7 | Leave type `is_paid`, `annual_allowance` and `is_encashable` have no screen, and leave types cannot be created | time_leave | admin | field | Paid days, LOP and F&F encashment run on preset values the company cannot change |
| 8 | Timesheet `is_overtime` (paid by payroll) has no screen; `overtime_amount` is computed and never paid | projects / payroll | manager, HR | field | Project overtime can never be flagged, so it is never paid |
| 9 | Asset F&F recovery override has no screen; `useful_life_months` is on screen but ignored; recovery % is owner-only and invisible to HR | hr | HR | field | Asset recovery deducted from final pay cannot be corrected, and the value shown is not the one used |
| 10 | Super-admin company edit is unaudited, skips approval and does not end sessions on "suspended"; deactivate has no screen | identity | super admin | feature | A company can be activated or "suspended" with no record, and suspended users stay signed in |
| 11 | Client-portal access grants are not audited | projects | admin | feature | Outside people can be given project data with no audit trail |
| 12 | Hike approvals are not checked against the hike budget | performance | HR | field | Approved raises can exceed the budget with no warning |
| 13 | Payment-batch "paid" sends no salary-disbursed notice; asset damage deductions are not notified | payroll / hr | employee | field | Employees are not told they were paid or charged |
| 14 | A mandatory custom field blocks employee creation and onboarding conversion; no screen can fill custom fields | hr / onboarding | HR | feature | Marking one field mandatory stops all hiring from the screens |
| 15 | 17 timesheet settings change nothing (8 read only as the default, 9 never read), and nobody can change them by default | settings / projects | admin | feature | The company believes daily and weekly hour limits and approval rules apply; they never do |
| 16 | 14 performance settings change nothing | settings / performance | admin | feature | Review, goal and calibration rules look configured and are ignored |
| 17 | 33 settings cannot be changed by any role by default (the owner's grants are fixed) | settings | admin | feature | Profile, privacy, timesheet, nav and four performance settings are read-only for everyone |
| 18 | Privacy "Each employee chooses" has no screen (and the card calls a wrong URL); `privacy.mobile_number` and `search_by_mobile` do nothing | hr / settings | employee | field | Employees cannot hide their birthday or mobile number even when the company allows it |
| 19 | Notice-period settings never apply to screen-created employees | hr | HR | field | The per-level notice defaults are overridden by hard-coded numbers in the form |
| 20 | Half-day threshold and timezone overrides are ignored | settings / time_leave | HR | field | A per-location or per-person half-day rule looks saved but attendance status (and pay) uses the company value |
| 21 | Five on-screen performance template and cycle options do nothing (`rating_lock`, auto publish, add reportees, restrict final rating, employee feedback) | performance | HR | field | HR switches them on and nothing changes |
| 22 | Continuous reviews, feedback, skills, libraries, extensions and calibration edit have no screen; eval-methods is probably broken | performance | all | feature | Whole performance features are unreachable |
| 23 | Probation decision, profile sections, contacts, resignation queue and asset edit have no screen | hr | HR, employee | feature | Routine HR actions need the API |
| 24 | Projects admin (statuses, templates, Gantt, workflow rules, client users, deletes) has no screen; workflow rules never run | projects | admin, manager | feature | Project setup and clean-up cannot be done; the client portal is unusable |
| 25 | Approval delegation: a table and a service with no route, no screen, never used | platform | manager, HR | feature | Approvers on leave cannot hand over |
| 26 | Shift margins, auto checkout and per-shift weekends; attendance export and edit; department shift assignment have no screen | time_leave | HR | field | Shift rules run on values nobody can change |
| 27 | `nav.*` settings and `profile.photo_*` settings are displayed but dead (no photo feature) | settings | admin | field | Settings for features that do not exist |
| 28 | Company PAN, GST and country cannot be corrected; no "sign out everywhere"; no owner close-company screen | identity | super admin, all | field | Wrong statutory company IDs cannot be fixed after registration |
| 29 | Dead columns: chat read markers, `Department.cost_centre`, `Designation.department_id`, `Company.notice_period_defaults`, project `visibility`, `is_strict` and others | several | none | field | Stored data nothing uses |
