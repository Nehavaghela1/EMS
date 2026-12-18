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
