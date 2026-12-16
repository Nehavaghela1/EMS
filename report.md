# EMS Progress Report

## PR #162 (`feat/46-47-48-design-system-overrides`)
- `608c76d`: WP46 design system tokens (`global.css`), `docs/design_system.md`, 11 primitives in `frontend/src/shared/ui/` + 10 passing unit tests.
- `66c247e`: Converted `CompanyLocalePage.tsx`, `PeopleListPage.tsx`, `RolesPermissionsPage.tsx`.
- `076a803`: Removed remaining inline styles in `src/modules/settings`.
- `9fb1444`: WP48 override consumers (`WorkCalendarResolver`, `payroll/service.py`), `SettingsService` per-instance cache, `tests/rules/test_48_override_consumers.py` (O1–O5 passing), `scripts/package_gate.sh` opt-in `mutmut`.
- `a052578`: WP51 parallel CI jobs (`frontend` + `backend`), fast tests first, `scripts/preflight.sh`, `CLAUDE.md` rules.
- `6043e0b`: Pile A + B1 fixes (`Card` `aria-labelledby`, `DataTable` `widthClass` + `<th scope="row">`, updated WP46 test assertions — 26/26 passing).
- `3bc2ee5`: Fixed `settingsNav.ts` authoritative grant check (10/10 passing) and `DashboardPage.tsx` default tab `"dashboard"`.
- **CI status (PR #162)**: `CI/frontend` failed in **32s** (parallel job working as intended); `CI/backend` pending.

## Decisions (flagged for Neha)
- **Employee & Manager default landing tab**: Changed `homeTab` default in `DashboardPage.tsx` from `"overview"` to `"dashboard"` so employees land directly on the tab containing Announcements and widgets instead of an Overview tab that hides them.
- **`settingsNav` permission gate**: Renamed `canOpen` in `settingsNav.ts` to `canOpenSettingItem` and made the grant check authoritative (removing the duplicate `canOpenPath` gate; `AccessGuard` still guards the route).

## WP47 (`feat/47-settings-rollout`)
- `3fa9fe2`: Converted `ClearanceChecklistPage.tsx`, `GroupsPage.tsx` (styled select), `ImportExportPage.tsx` to `PageShell`.
- `cfd9cfe`: Converted `NotificationsPage.tsx` to `PageShell`.

## WP52 (`tests/rules/test_52_every_setting_is_reachable.py`)
- Part C test created; fails with 11 unreachable keys:
  `payroll.enabled_letters`, `profile.self_edit_contacts`, `profile.max_personal_emails`, `profile.max_phones`, `profile.self_editable_fields`, `profile.photo_updated_by`, `profile.photo_needs_approval`, `privacy.birthday`, `privacy.work_anniversary`, `privacy.mobile_number`, `privacy.search_by_mobile`.
