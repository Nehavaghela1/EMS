# Work prompt 37 — Configuration roadmap (WP40 finish, then WP41 to WP48)

Written 14 Dec 2026 by the Claude session that built WP40. Read the whole file before you start.
It is a hand-over: the person who asked for this work will tell you "continue" or "do WP4x".
Work one package at a time, in the order of section 4, unless they name another one.

---

## 0. What the owner wants (business view, in plain words)

The owner compared EMS Pro with Zoho People, screen by screen, and wants this:

1. **Everything an HR admin may want to decide is a setting, not code.** No business rule,
   limit, label or country fact written into Python or TypeScript. A company makes its own
   policy; if it never touches a setting, a sensible **default** applies, and the default is
   always **exactly how the product behaves today** (no surprise for existing companies).
2. **Policies can differ for different people.** Zoho calls these "specific policies":
   the company default, overridden for a location, a department, a group, an employment type
   or one person, with a fixed priority order. We already have **groups** (saved audiences);
   use them.
3. **Clean, smooth screens.** Tick boxes, toggles, small number boxes, dropdowns. Every
   setting has a one-line description. No new top-level menus: keep our sidebar and the
   Settings tabs (My account, Company, People, Attendance, Leave, Payroll, Performance,
   Workplace, Security). Inside a tab, everything for that area is found in one place.
4. **Not a copy of Zoho.** Take the *configurability*, not the screens. Where Zoho has a
   separate area (Extend service, Automation), we put the option next to the thing it changes.
5. **Backend first, but each package also ships its screen and frontend tests.**

Concrete complaints from the owner's screenshots (14 Dec):

- *My account → Profile and password*: as owner she **cannot add her own personal email or
  mobile number**. Employees' right to add/edit their own contact details must be
  configurable (off / directly / with approval; how many emails and phones; which fields).
- *Sign-in security*: works (two-step sign-in, signed-in devices). Add **email code
  verification** for any newly added or changed email.
- *Company → Profile and locale*: too thin. Missing: what employees may share (birthday,
  work anniversary, mobile number), who may change a profile photo, 12/24-hour time, week
  start, recycle-bin retention, notification and announcement settings.
- Leave, attendance, timesheet, approvals: Zoho offers many more rules (listed per package
  below). Add them as configuration.

---

## 1. Standing rules (read `CLAUDE.md` too; these are the ones that bite)

- `docs/EMS_PRO_DEV_SPEC.md` is the source of truth. **Each package adds its own section to
  the spec** (see "Structures and statutory (WP40)" for the style) in the same commit.
- Module layout: `models.py` (tables only), `schemas.py`, `repository.py` (queries only,
  never commits), `service.py` (rules, owns the commit, raises `AppError` subclasses),
  `router.py` (HTTP only).
- Every new tenant table: inherits `TenantBase`, **RLS policy in the same migration**, an
  **isolation test** (another company's row → 404). `company_id` only from the JWT.
- Another company's resource → **404**, never 403. Missing and not-allowed give the same 404.
- Money: `Decimal`, explicit rounding. No statutory rate or threshold in code.
- Every company route uses `require_permission(key, level, scope)`. A **new route** must be
  added to BOTH `tests/security/route_permissions.py` (`ADDED_ROUTE_PERMISSIONS`) and
  `tests/security/route_policy.py`, or `tests/security/test_route_access_matrix.py` fails.
  A new permission key goes in `app/core/permission_catalogue.py`.
- Every write is audited with `AuditService.record(...)` in the same commit. Never put a
  password, token, email code, bank or ID number in the audit `details`.
- Rate-limited routes (`@limiter.limit`) need a 429 test.
- Never `git push` to main, never force-push, never touch `.env` or `.github`, never
  `alembic downgrade`, never `git checkout/switch/reset/stash` unless told. Agents do not run
  `alembic upgrade` by hand: the test suite migrates its own database.
- **One package = one branch from up-to-date `main` = one PR to `main`.** Do not stack PRs.
  A package that changes how pay is *computed* always gets its own PR.
- **Do not ask the owner technical or country questions.** Decide, record the choice in the
  report. Ask only business questions, one at a time, in plain words. Turn "A or B?" into a
  company setting with a default.
- Dates in tests: anything compared with today is computed from `app.core.time.utcnow()`,
  never typed.

### The settings registry (use it; do not invent another mechanism)

- `app/core/settings_catalogue.py`: one `SettingSpec` per setting (key, section, label,
  description, type, default, permission, change_level, choices, min/max). Types: decimal,
  integer, boolean, text, choice, choices, timezone, weekdays.
- Values live in `company_setting_values` (JSONB per key); no row = default.
- Read in a service with `SettingsService(self.db).value(company_id, "area.key")`.
- Screen: `frontend/src/modules/settings/pages/CompanyLocalePage.tsx` renders any list of
  keys as a section (`SECTIONS` array, `CHOICE_LABELS` map). `ModuleSettingsPages.tsx`
  mounts a page per section. The left menu of each tab is
  `frontend/src/modules/settings/layout/settingsNav.ts`.
- A rule that is a *list of things* (policies, levels, templates) gets its own table, not a
  setting.

### What already exists (check before building; build only the gaps)

| Area | Exists today |
|---|---|
| Approvals | `app/core/approval_forms.py`: forms leave, regularization, profile_change, goal, timesheet, salary_revision; levels per form (reporting chain, manager, role, named person); Settings → Workplace → Approvals |
| Notifications | `app/core/notification_events.py`: every event, on/off per recipient for in-app and email; Settings → Workplace → Notifications; email templates in Settings → Templates |
| Groups | `employee_groups` + conditions (position, level, department, location) + include/exclude people; `GroupService.member_ids / is_member` |
| Attendance policies | `attendance_policies` (group_id, priority, late grace minutes, late/short/missed-punch penalties deducted from a leave type) |
| Work calendars | per location: weekend days, which Saturdays are off, half-day weekdays |
| Leave types | allowance, accrual yearly/monthly, year-end action (carry cap / carry all / lapse / encash), carry expiry months, negative balance limit, sandwich rule, max consecutive days, paid/unpaid, requires approval, group_id |
| Overtime | `overtime_policies` (group, priority, multiplier, wage base) |
| Shifts | shifts with allowances, rotations, roster, day overrides (WP37) |
| Holidays | per location/department, optional holidays with yearly limit, copy a year (WP38) |
| Departments | deputy head, status, cost centre, headcount limit + rules (WP39) |
| Employee fields | visible/mandatory/order per field; HR-defined custom fields (work prompt 25) |
| Profile changes | setting `hr.profile_fields_needing_approval` (first_name, last_name, personal_email, phone, gender) |
| Sign-in | two-step sign-in (authenticator), company MFA policy, signed-in sessions with sign-out |
| Payroll | WP40: component settings, structure scope, PT by work location, pay day, cut-off |

---

## 2. Finish WP40 first (it was not committed when this file was written)

Branch `wp/40-structures-statutory` (from main at `364bdae`). All work is in the working
tree, **not committed**. Migration `a7c9e1f3b5d8` (down: `f6b8d4e0a2c5`).

Already proven in the session: `ruff check .`, `ruff format --check .`, `mypy app` clean;
one alembic head; new tests 9 rule + 7 unit pass; CI-style
`tests/rules/test_40_* tests/unit tests/security` 175 passed; 16 backend and 6 frontend
deliberate breaks each caught; frontend lint, build, vitest 436 passed.
The **full** backend suite was still running.

To finish:
1. Run the full suite once: `pytest -q -rs` (see section 6 for the environment). Fix any
   failure that comes from WP40 (likely suspects: tests that assert the payroll run's
   response keys, the settings catalogue count, or the structure response shape).
2. `git status --short` must show only WP40 files (plus untracked `work_prompt_*.md`,
   `report.md`, which are never committed).
3. Commit: `feat(wp40): structure and component settings, structure scope, PT by work
   location, pay day and attendance cut-off` (end with the Co-Authored-By line from the
   session rules).
4. Push the branch, open ONE PR to `main` titled "WP40: salary structure and statutory
   settings". Body: one section per feature, the proof list above, migration note
   ("run `alembic upgrade head` after merging"). It changes pay computation (PF/ESI wage,
   proration, rounding, taxable income), so it is its own PR.
5. Confirm a CI run exists for the pushed SHA (`gh run list --branch wp/40-structures-statutory`);
   if none, `gh workflow run CI --ref wp/40-structures-statutory`.
6. Update `report.md` (top section) and this file's status table (section 8).

---

## 3. Shared design for every package below

### 3.1 How a setting looks on screen (apply to every new setting)

- Grouped in a card with a title and one-sentence description, like Zoho's sections.
- Each row: label, one-line help text under it, the control on the right.
- A small **"Default"** badge when the company has not changed it, **"Changed"** with a
  "Reset to default" link when it has (reset = delete the `company_setting_values` row).
- When a specific policy overrides it for some people (WP41), a chip
  "Different for 2 groups" that links to the overrides.
- Saving: one Save button per page (as today in `CompanyLocalePage`), disabled until
  something changed; success toast; server error text shown as is.
- Every setting needs a `CHOICE_LABELS` entry for each choice (plain words, never the key).

### 3.2 Tests every package must have

Backend (`tests/rules/test_4X_<name>.py`, docstring listing each rule as T1, T2, …):
- each rule: the allowed case and the refused case with the exact status (400/403/404/409/422);
- defaults: a company that changed nothing behaves exactly as before (one test per area);
- other company → 404 for every new `{id}` route; employee role → 403 on configure routes;
- each new tenant table: isolation test;
- each write: one audit row with the right action and no sensitive value;
- each rate-limited route: 429.

Frontend (`frontend/src/modules/<area>/__tests__/` or settings `__tests__`):
render the real page, act with `userEvent`, assert what the user sees and the request sent;
mock only the API module (`vi.mock("../api")`); no `any`; never re-test a backend rule;
a missing screen is `it.todo("GAP: ...")`.

Mutations (deliberate breaks) — **mandatory**: for every rule, edit the real code to break
it, run only its test, copy the raw `FAILED` line into the report, restore the file.
Do it with a script that copies the file to `.bak`, patches it, runs the test, and restores
in a `finally` (see section 6). At the end `grep -rn MUTATION app tests frontend/src` prints
nothing. A break that is not caught means the test is weak: fix the test, re-run the break.

---

## 4. The packages, in order

Each package: **Goal** (business) → **Exists** → **Backend** → **Frontend** → **Tests** →
**Breaks** → **Done when**.

---

### WP41 — Specific policies engine + settings comfort

**Goal.** Any setting in the registry can have a different value for some people, like
Zoho's "Specific policies" with "applicability priority order". Plus the "Default /
Changed / Reset" comfort and a settings search box.

**Exists.** Settings registry (company-wide only). Groups engine. Attendance and overtime
policies already use `group_id + priority` (their own tables; leave them as they are).

**Backend.**
- New table `company_setting_overrides` (TenantBase, RLS, isolation test): `key`,
  `scope_type` (`employee`, `employment_type`, `department`, `location`, `group`),
  `scope_value` (uuid or text for employment type), `value` (JSONB, same canonical form as
  the setting), `note` (text ≤ 255). Unique (company, key, scope_type, scope_value) for
  live rows.
- `SettingSpec` gets `overridable: bool = False`. Only overridable keys accept overrides
  (422 otherwise). Mark as overridable at least: `attendance.full_day_hours`,
  `attendance.half_day_hours_threshold`, `attendance.pay_mode`,
  `attendance.worked_hours_basis`, `attendance.weekend_days`,
  `payroll.attendance_cutoff_day`, `leave.optional_holidays_per_year`, and every new
  per-person rule added by WP42–WP47.
- Resolution, one function `SettingsService.value_for(company_id, key, employee)`:
  priority **employee → employment type → department → location → group (lowest
  `priority` number first, then oldest) → company value → default**. Document it in the
  spec. Services that decide something *for a person* must call `value_for`, not `value`.
  Change the existing call sites for the keys marked overridable.
- Routes (permission = the setting's own permission, `configure`):
  `GET /companies/me/settings/{key}/overrides`, `PUT …/overrides` (replace the whole list,
  so ordering is explicit), `DELETE /companies/me/settings/{key}` (reset to default; also
  add `is_default: bool` to each item of the existing `GET /companies/me/settings`).
- Unknown department/location/group/employee id → 422 (same wording as WP40 scope check).
- Audit: `SETTING_OVERRIDES_SET`, `SETTING_RESET`.

**Frontend.**
- In `CompanyLocalePage` rows: Default/Changed badge + "Reset to default" link.
- Under an overridable setting: "Different for some people (2)" link opening a side panel:
  a list of rows `[Applies to: type ▾] [which ▾] [value control] [remove]`, "+ Add", Save.
  The value control is the same control as the setting itself.
- Settings search box at the top of the Settings layout: filters the left-menu items and
  setting labels as you type (client-side over `settingsNav.ts` + the settings list).

**Tests.** T1 override saved and returned; non-overridable key → 422; unknown scope id
→ 422. T2 resolution order (one employee in a group, a department and a location, each
with a different value → employee wins; remove it → employment type wins; … down to the
default). T3 one real consumer uses it (e.g. `attendance.full_day_hours` for a department
changes that person's half-day/LOP result in a payroll run). T4 reset deletes the row and
`is_default` turns true. T5 isolation + 404 + 403 + audit. Frontend: badge and reset
link; adding an override row sends the right body; search filters the menu.

**Breaks.** Priority order swapped; `value_for` falls back to company value even when an
override matches; overridable check removed; reset not deleting; consumer still calling
`value`.

**Done when.** Gates green, spec section "Specific policies (WP41)", PR open.

---

### WP42 — My account, contact details, verification, privacy

**Goal.** The owner and every employee can manage their own contact details within rules
HR sets; any new email is verified by a code; employees decide (within company rules)
what others see.

**Exists.** "Profile and password" page; `hr.profile_fields_needing_approval`; two-step
sign-in; profile change approval form. **Investigate first** why the owner cannot add a
personal email or phone on My account (missing employee row for the owner? the page only
reads? the route refuses owner?) and fix the root cause.

**Backend.**
- Settings (section `profile`, permission `hr.employees`, configure):
  - `profile.self_edit_contacts`: `off` / `direct` / `approval` (default: today's
    behaviour — check what employees can do now and make that the default).
  - `profile.max_personal_emails` (0–3, default 1), `profile.max_phones` (0–3, default 1).
  - `profile.self_editable_fields` (choices: personal_email, phone, address,
    emergency_contact, photo, …; default = what is editable today).
  - `profile.photo_updated_by`: `employee` / `hr_only` (default employee);
    `profile.photo_needs_approval` (default false).
  - Privacy, each `hidden` / `employee_chooses` / `shown`: `privacy.birthday`,
    `privacy.work_anniversary`, `privacy.mobile_number` (defaults: what is shown today;
    birthday/anniversary are not shown anywhere today, so `employee_chooses`).
  - `privacy.search_by_mobile` (default false).
- Contacts: if the employee model holds one personal email and one phone, add a table
  `employee_contacts` (TenantBase, RLS): `employee_id`, `kind` (email/phone),
  `value`, `label` (personal, home, …), `is_primary`, `verified_at`. Migrate the existing
  single values into it as primary rows. Work email stays on the user and is HR-only.
- Email verification: `POST /me/contacts/emails` stores the email unverified and sends a
  6-digit code (hash stored, 10-minute expiry, 5 attempts, rate limit 5/hour per user);
  `POST /me/contacts/emails/{id}/verify {code}`. Unverified emails are never used for
  sending. Use the existing OTP helper in `app/core/otp.py` if it fits. Never log or audit
  the code. Phones: store without verification (SMS is out of scope; say so in the spec).
- Employee privacy choices: `employee_privacy` columns or table (`share_birthday`,
  `share_anniversary`, `share_mobile`), used only when the company setting is
  `employee_chooses`.
- Birthdays and work anniversaries: `GET /people/celebrations?days=7` returns the people
  whose (shared) birthday or anniversary falls in the window; the dashboard shows it.
  Respect the privacy settings in the query, not in the frontend.
- Directory and search: mobile number returned only if shown/shared; search by mobile only
  when `privacy.search_by_mobile`.

**Frontend.**
- My account → Profile and password: cards "My email addresses" (list, Add, Verify with
  code dialog, Make primary, Remove), "My mobile numbers", "Emergency contact",
  "Change password", "What I share" (three toggles shown only when the company setting is
  `employee_chooses`). Buttons hidden when the company does not allow the action; a short
  line says why ("Your company manages this").
- Company → new page "Employee self-service and privacy" with the settings above.
- Dashboard: "Celebrations this week" card.

**Tests.** T1 owner can add personal email and phone (the reported bug). T2 each
`self_edit_contacts` value (off → 403, direct → saved, approval → creates a profile
change request). T3 max counts → 409 beyond the limit. T4 verification: wrong code 422,
expired 422, 6th attempt 429, right code verifies; code absent from audit and logs.
T5 privacy: hidden/employee_chooses/shown for each item in directory, search and
celebrations. T6 photo rules. T7 isolation/404/audit. Frontend: add-and-verify flow,
hidden buttons when not allowed, "What I share" toggles send the right body.

**Breaks.** Limit check removed; code compare always true; expiry ignored; privacy filter
skipped in the celebrations query; approval mode saves directly.

---

### WP43 — Company profile, locale, announcements, notification channels

**Goal.** "Profile and locale" as complete as Zoho's Organization details.

**Exists.** Name, address, city, state, PIN, timezone, date format, name display;
announcements with groups; notification switches per event.

**Backend (settings unless noted).**
- `locale.time_format` (`24h`/`12h`, default 24h); `locale.week_starts_on` (weekday,
  default Monday); `company.recycle_bin_months` (1–12, default 1) with a daily task that
  hard-deletes soft-deleted rows older than that **only for tables the spec lists as safe**
  (never payroll, audit or anything a payslip refers to — write the list in the spec).
- Company profile fields: logo (file through `validate_document_upload`, images only),
  phone, website, registration numbers as a **country-driven list** (labels come from the
  country pack, not code).
- Announcements: `announcements.who_can_post` (`hr_only` / `hr_and_managers`, default =
  today), `announcements.comments` (off/on, default off), `announcements.default_expiry_days`
  (0 = never), `announcements.require_acknowledgement` per post (column + "I have read it"
  route + HR list of who has not).
- Notifications: a master switch `notifications.email_enabled` (off stops all email,
  default on) and quiet hours (`notifications.quiet_from` / `quiet_to`, in-app still
  delivered, email deferred). Keep the per-event screen.

**Frontend.** Company → Profile and locale gets cards "Company", "Branding" (logo),
"Locale" (adds time format, week start), "Data retention". Workplace → Announcements
settings page. Notifications page: master switch on top. Every date/time display uses the
`time_format` (one shared formatter; find it and extend it, do not add a second).

**Tests.** Each setting default + changed behaviour; recycle-bin task deletes only listed
tables and only older rows; acknowledgement flow; master email switch stops sending
(assert the email task is not queued). Frontend: new controls send the right keys; time
shown in 12h when set.

**Breaks.** Recycle task ignores the safe list; master switch ignored; acknowledgement
allowed twice.

---

### WP44 — Leave policy depth and leave request rules

**Goal.** A leave type is configured like Zoho's 4-step leave policy: Details,
Entitlement, Applicability, Restrictions; plus company-wide leave request rules.

**Exists.** See the leave types row in section 1 (accrual, year end, carry expiry,
negative balance, sandwich, max consecutive days, group_id).

**Backend — new columns on `leave_types` (defaults = today's behaviour):**
- Details: `color`, `description`, `unit` (`day`/`hour`, default day), `valid_from`,
  `valid_to`.
- Entitlement: `effective_after_months` (0), `effective_from` (`joining`/`confirmation`),
  `prorate_on_joining` (bool), `accrual_day` (day of month/year the credit happens).
- Applicability: keep `group_id`; add `gender` (any/female/male/…), `employment_types`
  (array), `exclude_group_id` (exceptions).
- Restrictions: `allowed_durations` (full/half/quarter/hourly), `allow_past_days` (null =
  not allowed / N days), `allow_future_days` (null = unlimited), `min_notice_days`,
  `min_per_request`, `max_per_request`, `min_gap_days`, `max_requests_per_period` +
  `request_period` (week/month/year), `document_after_days` (an attachment required above
  N days), `cannot_combine_with` (array of leave type ids), `admin_only` (only HR applies
  it for someone), `allow_exceeding_balance` (existing negative limit covers part — reuse).
- Company leave request rules (settings, overridable via WP41): who can cancel
  (`leave.cancel_past_by`: employee/manager/approver choices, `leave.cancel_future_by`),
  `leave.cancel_reason_required`, `leave.allow_partial_cancel`,
  `leave.extension_allowed` + `leave.extension_reason_required`,
  `leave.max_advance_months` (how far ahead a request may be, default 12),
  `leave.unpaid_leave_lop` (`this_month` / `next_month`, default this_month) and
  `leave.lop_reversal` (on/off: converting leave to attendance in a paid month creates an
  arrears line through the existing 8.7 correction).
- Every rule is checked in `LeaveService` when a request is made, with a clear 422/409
  message that names the rule ("Casual leave needs 2 days' notice").

**Frontend.** Settings → Leave → Leave types: the edit screen becomes a 4-step wizard like
the owner's screenshot (stepper at the top: Details · Entitlement · Applicability ·
Restrictions; Back/Next; Save on any step). List shows color dot, Paid/Unpaid, unit and an
on/off toggle. New page Leave → "Leave request rules" with a permission grid (rows: past
leave in current pay period / today and future / past leave in this year; columns:
Employee (self), Reporting manager, Approvers) built from the settings. The apply-leave
form only offers allowed durations and shows the document upload when required.

**Tests.** One test per restriction (allowed and refused), applicability (gender,
employment type, exception group), effective-after, prorate, cancel/extend rules,
`max_advance_months`, LOP next month and reversal through a payroll run. Defaults test:
an untouched leave type behaves exactly as before. Frontend: wizard steps send the full
body; apply form hides disallowed durations; document field appears above N days.

**Breaks.** One per restriction (remove the check), applicability ignored, cancel rule
ignored, LOP still this month when set to next.

---

### WP45 — Attendance policy depth

**Goal.** Zoho-level attendance configuration, per company and per specific policy.

**Exists.** Work week and hours, attendance pay mode, worked-hours basis, attendance
policies (grace, penalties), location calendars, geofence radius on locations, check-in.

**Backend.**
- Methods on/off (settings): `attendance.method_web`, `attendance.method_mobile`,
  `attendance.regularization_enabled`, `attendance.on_duty_enabled`,
  `attendance.permission_hours_enabled` (short time away), `attendance.breaks_enabled`.
  Turning a method off refuses that action (409/422) and hides it.
- Working hours: `attendance.expected_hours_mode` (`shift`/`manual`),
  `attendance.max_hours_per_day` (0 = none), rounding
  (`attendance.round_checkin_minutes`, `attendance.round_checkout_minutes`, direction).
- Check-in rules: `attendance.notes_required`, `attendance.location_required`,
  `attendance.block_on_leave`, `attendance.block_on_non_working_day`,
  `attendance.same_source_checkout`.
- IP restriction: table `attendance_ip_ranges` (TenantBase, RLS: from_ip, to_ip,
  applies_to group or all) — check-in from outside → 403 with a clear message.
- Reminders and deviation alerts (Celery beat, one task, company timezone):
  `attendance.remind_checkin_minutes_before`, `attendance.remind_checkout_minutes_after`,
  alerts for late check-in, early check-out, missed check-in, short hours — each on/off,
  recipients employee and/or manager. Add the events to `notification_events.py` so the
  Notifications screen controls them.
- Pay-day inclusion: `attendance.payable_weekends`, `attendance.payable_holidays`
  (defaults = today's payroll behaviour; read where working days are counted).

**Frontend.** Attendance tab left menu: Methods · Working hours · Check-in rules ·
Grace and penalties (existing policies page) · Reminders and alerts · IP restrictions.
Methods page = list of toggles with description (like the owner's Time Tracker
"Methods" screenshot).

**Tests.** Each method off refuses; rounding math; max hours cap; each check-in rule;
IP inside/outside; reminder task sends only to the right people at the right time (freeze
time with a computed date); payable weekends/holidays change working days in a run.

**Breaks.** One per rule.

---

### WP46 — Approvals depth

**Goal.** Like Zoho's "Add approval": per form, criteria, levels, auto-approve/reject,
messages.

**Exists.** Levels per form (section 1). **Check** `app/core/approval_forms.py` and the
Approvals page before building.

**Backend.**
- Several flows per form, each with **criteria** (reuse group conditions: department,
  location, level, position, employment type, plus form fields such as leave type and
  number of days) and an **order**; the first matching flow is used; no match → the
  form's default flow.
- Outcome per flow: `levels` (as now) or `auto_approve` / `auto_reject` with a reason.
- Per level: escalate after N days to the next level or to HR (`escalate_after_days`,
  daily task).
- Messages: subject/body per outcome using the existing Templates engine and merge fields.
- New forms: shift change request, overtime, reimbursement (if not already approval-driven
  — check), on-duty, permission hours (from WP45).

**Frontend.** Approvals page: per form a list of flows (drag to order), each opens a 4-part
editor: Details · Criteria · Approvers (or Auto approve / Auto reject) · Messages.

**Tests.** Criteria matching picks the right flow; order matters; auto-approve/reject
outcomes; escalation task; messages rendered with merge fields; default flow unchanged
for companies that add nothing.

**Breaks.** Criteria ignored; order reversed; escalation never fires; auto outcome ignored.

---

### WP47 — Timesheet and time-log rules

**Goal.** Zoho Time Tracker configuration for our projects/timesheets module.

**Exists.** Projects, tasks, time entries with approval, member rates, budget alerts.

**Backend (settings, overridable).**
- Logging methods: `timesheet.log_total_hours`, `timesheet.log_start_end`,
  `timesheet.log_timer` (if a timer exists; otherwise only the first two).
- Restrictions: no logs for future dates / past dates older than N days / weekends /
  holidays / unpaid leave / paid leave; `timesheet.overlap` (`allowed`/`warn`/`blocked`);
  `timesheet.max_hours_per_day` and `per_week`; within task estimate; within attendance
  hours; zero-duration refused; log date within project/task dates.
- Fields: show/mandatory per field (description, task, billable, attachment).
- Defaults: billable by default yes/no; who can edit/delete logs (employee, manager,
  project manager); approver may edit hours while approving; approval/rejection comment
  required.
- Pay: include only approved hours in payroll (`timesheet.payroll_approved_only`, default
  = today).

**Frontend.** Projects settings page with cards Methods · Restrictions · Fields
(Show/Mandatory grid like the owner's screenshot) · Permissions · Preferences.

**Tests / Breaks.** One per restriction and per permission; payroll uses only approved
hours when set.

---

### WP48 — Payslip and letters look

**Goal.** Company logo and colours on payslips and letters; which fields show; footer
text; per-company template.

**Backend.** Settings: `payslip.show_logo`, `payslip.show_employer_contributions`,
`payslip.show_ytd`, `payslip.show_leave_balance`, `payslip.show_attendance_summary`,
`payslip.footer_text` (≤ 500), `payslip.show_bank_last4` (never the full number).
Use them in `app/modules/payroll/pdf_export.py` and the payslip API. Component
`payslip_name` / `hide_when_zero` already exist (WP40).

**Frontend.** Payroll → "Payslip look" page with the toggles and a live preview (render the
payslip component with sample data).

**Tests.** Each toggle changes the PDF text (extract text from the PDF in the test) and
the API; bank number never more than last 4.

---

### Later (not ordered yet; ask the owner when the list above is done)

Shift settings (shift change request notice hours, who can view/edit the roster, notify on
change, minimum hours for shift allowance); performance review methods (KRA, goals, skills,
competencies; self / manager / multi-rater / continuous reviews; rating scales and
normalisation); pay periods with "total work rule" bonus slabs; sandwich-leave auto-reverse;
password-protected exports; calendar (Google/Microsoft) sync.

---

## 5. Navigation (keep, tidy)

- Keep the left sidebar and the Settings tabs as they are.
- Inside each Settings tab the left menu lists that area's pages (it does already, from
  `settingsNav.ts`). New pages go in the right tab:
  - My account: Profile and password, Sign-in security, What I share (WP42).
  - Company: Profile and locale, Branding, Locations, Notice periods, Data retention.
  - People: … , Self-service and privacy (WP42).
  - Attendance: Methods, Working hours, Check-in rules, Grace and penalties, Reminders and
    alerts, IP restrictions, Shifts, Shift rotation and roster.
  - Leave: Leave types (wizard), Leave request rules, Leave year, Holidays, Optional
    holidays.
  - Payroll: Pay basis and raises (now with pay day and cut-off), Run checks, Structures
    and statutory, Overtime, Payslip look.
  - Workplace: Groups, Approvals, Notifications, Announcements, Templates, Import and
    export, Audit log, Projects and timesheets.
  - Security: Company sign-in policy, Roles and permissions.
- Every item keeps its permission key and minimum level in `settingsNav.ts`.

---

## 6. How to run things (exact commands)

Environment for backend tests: a file exporting `TEST_DATABASE_URL`, `TEST_MIGRATION_URL`
and `REDIS_URL` for the shared test database (`ems_pro_test`). The previous session kept it
at `/private/tmp/claude-501/s/685074778565/scratchpad/mutenv.sh`; if it is gone, rebuild it
(never print secrets, never read `.env`; ask the owner for the test database URL if needed).

```bash
source <mutenv.sh> && TZ=UTC venv/bin/pytest -q -p no:cacheprovider -W ignore <files>
# CI-style:
CELERY_TASK_ALWAYS_EAGER=false TZ=UTC venv/bin/pytest -q -p no:cacheprovider -W ignore -rs \
  <new test files> tests/security tests/unit
# full suite (takes a while; run once at the end; never two pytest processes at once):
TZ=UTC venv/bin/pytest -q -p no:cacheprovider -W ignore -rs
venv/bin/ruff check . && venv/bin/ruff format --check . && venv/bin/mypy app && venv/bin/alembic heads
cd frontend && npm run lint && npm run build && npx vitest run
```

No-hardcoding gate: `gate36.sh` in the same scratchpad folder prints counts (country
codes, state names, rupee signs, scheme names, MUTATION). Counts may only go down in app
code. After WP40: IN_fe 45 (the +3 since WP39 are mock data in
`PayrollSetupPage.test.tsx`), states 50, mutation 0.

Deliberate-break script pattern (the WP40 one, `mut40.py`, is a good template):
a list of `(label, file, old_text, new_text, test_node)`; for each: assert `old_text`
occurs once, copy file to `.bak`, write the patched file, run the single test, restore in
`finally`, print the first `FAILED` line or "NOT CAUGHT". The patched code must stay valid
(a comment that swallows a comma breaks the file and proves nothing).

---

## 7. Report format (after each package, in `report.md`, top section, and to the owner)

Short and scannable:
1. What the owner can now set (plain words, one line each, with the default).
2. Proof: test counts (new backend, new frontend, full suite), each deliberate break with
   its raw `FAILED` line, gates, CI run id for the pushed SHA.
3. Migration id and "run `alembic upgrade head` after merging".
4. Choices made without asking (with the reason).
5. Anything left for the "frontend to fix later" list in `CLAUDE.md`.
Then the tracker cells per the `CLAUDE.md` section "Tracker sheet cells".

---

## 8. Status (update this table as packages finish)

| Package | State |
|---|---|
| WP40 Structures and statutory | Built and tested in the working tree; commit + push + PR pending (section 2) |
| WP41 Specific policies engine | Not started |
| WP42 My account, contacts, privacy | Not started |
| WP43 Company profile, locale, announcements, notification channels | Not started |
| WP44 Leave policy depth | Not started |
| WP45 Attendance policy depth | Not started |
| WP46 Approvals depth | Not started |
| WP47 Timesheet rules | Not started |
| WP48 Payslip look | Not started |
