# Phase 6 — finish HR

One branch (`phase/6-hr`), one PR, one commit per package. Stacked on `phase/5-templates`.

## 6.1 Department code and parent
- **Built:** `departments.code` (unique per company, ignoring case) and `parent_id`, with a loop check. `GET /departments/tree`. A department that has sub-departments cannot be deleted (409).
- **Screen:** code and "Part of" fields on Departments.
- **Tests:** `test_6_1_department_tree.py` and `DepartmentCodeParent.test.tsx`.

## 6.2 Employee code format
- **Built:** settings `hr.employee_code_prefix`, `hr.employee_code_separator` and `hr.employee_code_digits`. The defaults give exactly today's codes. A code already in use is skipped.
- **Screen:** an "Employee codes" section on Company & Locale, with the required note: "Existing employee codes will not change. This applies to new employees only."
- **Tests:** `test_6_2_employee_codes.py` and `EmployeeCodes.test.tsx`.

## 6.3 Second reporting manager
- **Built:** `employees.second_reporting_manager_id`, a dotted-line manager. Rules: same company, active, not the employee, not the first manager. The loop check covers both links. Leave and attendance approvals still follow the first manager only.
- **Screen:** a field on the employee form; the profile shows the name.
- **Tests:** `test_6_3_second_manager.py` (S1 to S4) and a vitest case.

## 6.4 Letter templates and letter requests
- **Built:** four letters (experience, relieving, bonafide, address proof) as templates on the 5.1 engine, with standard Indian-format default wording.
  - Employees ask for bonafide and address proof letters. HR issues or rejects them, or issues one directly; relieving and experience letters are issued after the last working day.
  - The text is rendered when the letter is issued and stored, so editing the template later never changes an issued letter.
  - The PDF (reportlab) is only for the employee and HR.
  - New table `letter_requests`. Spec 10.2g.
- **Screens:** My letters and Letter requests.
- **Tests:** `test_6_4_letters.py` (L1 to L9, including 429), an isolation test, and `Letters.test.tsx`.
- **This also closes the offboarding "exit documents" gap.**

## 6.5 Career history
- **Built:** `employee_career_events`, with one row per change of position, level, department or location, plus one per field set on joining. Each row keeps the names as they were then. `GET /employees/{id}/career-history`.
- **Screen:** a Career history card on the profile.
- **Tests:** `test_6_5_career_history.py`, an isolation test, and `CareerHistory.test.tsx`.

## 6.6 Bulk import and export engine
- **Built:** one engine driven by `app/core/import_catalogue.py`. It gives a CSV template from the form's columns, and an import that checks every row with the owning service's own create rules. Failed rows are reported with their line and reasons; the rest are imported. The CSV export has formula-safe cells.
  - **Forms:** departments, holidays and employees.
  - **Permissions:** import and export are separate keys per form, so the Roles and permissions grid controls them apart. This closes the 2.4 gap. Spec 10.2h.
- **Screen:** Import and export.
- **Tests:** `test_6_6_import_export.py` (I1 to I8, including 413, 422 and 429) and `ImportExportPage.test.tsx`.

## 6.7 Exit reasons (offboarding)
- **Built:** a fixed list of 11 voluntary and 6 involuntary reasons. The company picks which reasons it offers and whether one is required (default: not required, so exits work as before).
  - A resignation takes a voluntary reason and a termination an involuntary one.
  - Withdrawing or rejecting a resignation clears the reason.
  - New attrition report by reason (HR level).
- **Screens:** the exit forms now offer the company's list; there is a new settings section.
- **Tests:** `test_6_7_exit_reasons.py`, plus updates to `ResignationFnF.test.tsx`.

## 6.8 Clearance checklists (offboarding)
- **Built:** a checklist per clearance function. With items, that clearance is signed off only when every item is ticked; with none, the sign-off is as before.
  - Whoever may sign a clearance may tick its items.
  - Nobody ticks their own checklist.
  - No unticking after sign-off.
- **Screens:** a checklist editor in settings and tick boxes on the exit tab.
- **Tests:** `test_6_8_clearance_checklists.py`, an isolation test, and `ClearanceChecklist.test.tsx`.

## Deliberate breaks
Every package had at least two, each caught by the tests and then reverted. `grep -rn MUTATION app tests` is empty. Two were not caught the first time, and the tests were strengthened:
- **6.3:** the form builds its payload in two places, and removing only one was not caught. The test now covers the create path.
- **6.8:** a refused tick was saved before the read-back failed. The test now checks that nothing was recorded.

## Honest notes
- **Rate-limit tests.** The routes added in phases 4 and 5 have rate limits but no 429 tests. Phase 6 routes have 429 tests for the main write routes (letters and import). Adding the missing ones is a small follow-up.
- **Career history** starts with this release; earlier changes were never stored.
- **Import forms.** The engine has three forms today: departments, holidays and employees. Goals, leaves and salary structures are each a catalogue entry plus an `import_row` on their service. Each of those touches rules in phases 7 and 8, so they are left for then.
- **Employee import** sends each new employee an invitation, as adding them by hand does.
- **Money as float.** The exit tab still sends severance amounts with `parseFloat` (existing code). The backend parses them as Decimal. Added to "frontend to fix later".

Open for Neha: none.
