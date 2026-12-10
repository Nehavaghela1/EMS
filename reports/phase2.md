# Phase 2 — settings registry

One branch (`phase/2-settings-registry`), one PR shared with packages 1.8 and 1.9, one commit per package.

## Package 2.1 — the registry
Built: closed catalogue `app/core/settings_catalogue.py` (key, type, default, bounds, choices, section, permission key); table `company_setting_values` (RLS forced, isolation test); `GET/PUT /companies/me/settings` (Spec 10.2b, amended first). First settings: time zone, date format, name display.
Decided:
- Hybrid, as settled: definitions in code (same closed-catalogue pattern as the permission matrix, so a typo fails a test, not a payslip), company values in the table. A row exists only for an override; setting a value back to its default deletes it.
- "Who may change it" is the phase 1 matrix: each setting names a permission key; seeing needs `view`, changing needs the setting's level at company scope. The routes themselves need only `company.profile` view; each setting is checked in the service. A setting the caller may not see answers like an unknown key (422), so nothing leaks. A visible setting they may not change gives 403.
- Locale settings ride on `company.profile` (owner and HR operate). The time zone default is Asia/Kolkata. Nothing computes with the time zone or date format yet: they are stored and returned for screens and later consumers (the "company timezone for exit date" item stays parked).
- Decimals travel and are stored as strings, rounded half up to the setting's places.
Tests: `test_2_1_settings_registry.py` (S1 to S9), `tests/isolation/test_company_setting_values.py` (2).

## Package 2.2 — what existed moves in
Built: `full_day_hours`, `half_day_hours_threshold`, `attendance_pay_mode`, `worked_hours_basis` and notice periods L1/L2/L3 now live in the registry; migration `d7a3c5e8f1b2` copies each company's non-default values. `weekend_days`, `leave_year_start_month` and `payroll_working_days_basis` stay typed columns as decided, registered in the catalogue so the registry reads and writes them there.
Decided:
- `leave_year_type` also stays typed: it decides how `leave_year_start_month` is read, and splitting the pair across two stores would let them disagree. The screen shows one setting, "leave year starts in"; January is stored as a calendar year, any other month as a financial-style year from that month.
- Consumers (attendance, leave, payroll, projects) call `CompanySettingsReader.get_by_company`: the same call as before, answered through the registry, and `None` when the company has no settings row, so every existing fallback (including "no row means a calendar leave year") behaves exactly as before.
- `/companies/attendance-settings` and `/companies/notice-period-defaults` keep their request, response and audit shapes.
- The old columns stay, no longer read or written, until the copy is checked on production. Deferred, with reason: drop them in a later migration once Neha confirms the production copy (needs a production run).
- Spec 7.2 said `payroll_working_days_basis` defaults to `working_days`, while the model has always defaulted to `calendar_days`. Neha settled it: it is a per-company setting with three options and a `calendar_days` default. Spec 7.2 is amended.
- Two existing tests set moved values on the old row (`test_4_3_regularization` R6, `test_final_gaps_s_company_settings`); they now write the registry row, where the value lives.
Tests: `test_2_2_settings_moved.py` (M1 to M8).

## Package 2.3 — Company and locale screen
Built: `/settings/company`: company name and address, then Locale, Work week, Leave year and Payroll sections, each with a heading and one-line description. Untouched settings show in grey; changed ones show their default and a "Use default" action. One Save, top right, sends only what changed.
Decided:
- Interim: the leave year cannot change once the company has any leave balance or request (409), because it would shift every balance window in use. The real behaviour is settled for package 7.3 (configurable year-end handling: lapse, carry forward, carry forward with a cap, encash; with a preview of who changes). See question 3.
- The page route is HR admin and owner, like the other settings pages. The server still decides per setting.
Tests: `test_2_3_company_locale.py` (L1 to L3); `CompanyLocalePage.test.tsx` (6). Frontend mutation "always send the profile" → 2 FAILED, reverted.

## Honest notes
- Tests were written alongside the code, not before it, so there is no pre-code red result; mutations show the tests are load-bearing.
- My local runs migrated the shared `ems_pro_test` to `d7a3c5e8f1b2`, so branches without that migration cannot run locally against it. My session was not allowed to drop it. Runs now use their own `ems_pro_test_*` database and the shared one is untouched.

Open for Neha: none. Question 2 is answered; question 3 is settled for package 7.3.
