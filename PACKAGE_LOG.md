## Package 2 — Sweeps (headers, saved views, clickable counts)
Branch: feat/ui-02-sweeps            Cut from: feat/ui-01-permission-rendering (PR #177 still open, so stacked)
Status: pushed with known flake
Commits: e3ef920 remove page headers that repeat the nav · 122f92c saved views on six list screens · 82fa2f4 clickable people counts · (this log)
Suite: 1 failed, 3388 passed, 1 skipped (failure = test_locale_date_format, EPF rate for 2026-11-01)

New shared code others must use, not rebuild:
- frontend/src/shared/components/SavedViews.tsx — "Create View" bar + drawer; give it entity, columns, onChange
- frontend/src/shared/components/savedViewRules.ts — applyViewColumns / applyViewCriteria / cellText / viewColumnsOf
- frontend/src/shared/components/PeopleCountLink.tsx — a people count that opens /employees?<filter>
- frontend/src/shared/api/savedViews.ts — /saved-views client; backend in app/modules/platform (SavedViewService)
- frontend/src/app/__tests__/noDuplicateHeaders.test.tsx — fails on any h1 equal to a nav label; new pages are checked automatically

Decisions the next package inherits:
- PageHeader (both versions) takes no title when the nav names the page; actions stay. SettingsLayout has no "Settings" h1.
- NAV_SECTIONS is exported from AppLayout.tsx (the header test reads it); keep nav labels there.
- Saved-view entities are a fixed set: employees, departments, designations, leaves, attendance, assets. New key platform.saved_views (operate/own for all company roles).
- GET /employees accepts designation_id, grade_id, employment_type_id.
- Pass a stable (useCallback) onClose to shared/ui Drawer: an inline arrow refocuses the close button on every keystroke.

Known problems left open:
- test_locale_date_format fails on a FRESHLY CREATED ems_pro_test too (no EPF rate in force on 2026-11-01), not only after test_5_4; seed data gap, pre-existing.
- Dev DB ems_pro holds unmerged performance-template tables, so `alembic check` must run against ems_pro_test.
- CompanyBranding/Lifecycle/Privacy/ProfileSelfEdit pages are not routed anywhere; headers left as they are.

## Package 4 — Appraisal template
Branch: feat/perf-04-appraisal-template     Cut from: main 92890a1 (depends only on package 1)
Status: pushed with known flake (1 full run; frontend steps run by hand: lint clean, build ok, vitest 629 passed + 3 todo)
Commits: e6d6ee8 carry-over of feat/58 (performance only, migration re-chained) · 1fd7f51 backend rules, RLS fix, repository, advanced options · 68f4550 template wizard, list, my appraisal · (this log)
Suite: 1 failed, 3421 passed, 1 skipped (failure = test_locale_date_format, EPF 2026-11-01)

New shared code others must use, not rebuild:
- app/modules/performance/template_repository.py — TemplateRepository: all template/rater/cycle queries for templates
- frontend/src/modules/performance/components/TemplateWizard.tsx — stepper; FIELD_STEP routes a server error to its step
- GET /performance/cycles?template_id= — cycles using a template; PerformanceCyclesPage reads ?template_id

Decisions the next package inherits:
- PROVISIONAL: round_off_score = round to a whole number; default score precision 1 decimal; include_empty_modules defaults true (missing module counts 0).
- Structure fields lock (409, details.cycle_count) while any cycle uses the template; names and guidelines stay editable.
- Raters: only the employee, their reporting chain (can_approve_for) or HR manage them; anyone else gets 404; only the chosen rater may decline.
- publish_outcomes / "who can share results" not mapped to any column; no route assigns a template to a cycle yet (cycle wizard out of scope), so cycle_count is 0 in practice.
- test_58 expectations changed: 400 -> 422; T9 decline uses the rater (other user -> 404).

Known problems left open:
- moduleNav.ts (package 3) needs "Appraisal templates" and "My appraisal" entries once both are merged.
- Migration fa1b2c3d4e5f chains off a7d4e2c9b1f3 like package 3 b8e3f1a2c4d5: whichever merges second re-chains.
- CI on push did not start; dispatched run 50447227501.
