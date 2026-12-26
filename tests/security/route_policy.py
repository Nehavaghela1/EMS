"""Security Route Access Policy Specification.
Declares every HTTP endpoint in the application into:
- PUBLIC: No authentication required.
- AUTHENTICATED: Any logged-in user of the company.
- ROLES(...): Restricted to specific UserRoles via require_role(...).
"""

from typing import Any

from app.modules.identity.models import UserRole

PUBLIC = "PUBLIC"
AUTHENTICATED = "AUTHENTICATED"


def ROLES(*roles: UserRole) -> tuple[UserRole, ...]:
    return roles


# Exactly pinned list of PUBLIC routes
PUBLIC_ROUTES: set[tuple[str, str]] = {
    ("POST", "/api/v1/auth/activate"),
    ("GET", "/api/v1/auth/activate/{token}"),
    ("GET", "/api/v1/auth/check-username/{username}"),
    ("POST", "/api/v1/auth/forgot-password"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/mfa/verify"),
    ("POST", "/api/v1/auth/mfa/setup/start"),
    ("POST", "/api/v1/auth/mfa/setup/confirm"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/reset-password"),
    ("POST", "/api/v1/companies/register"),
    ("GET", "/api/v1/files/download/{file_id}"),
    ("GET", "/api/v1/industry-presets"),
    ("GET", "/health"),
    # Package 21: a candidate's pre-joining form, keyed by the invite secret in the body.
    ("POST", "/api/v1/onboarding/join/view"),
    ("POST", "/api/v1/onboarding/join/details"),
    ("POST", "/api/v1/onboarding/join/upload"),
}

PLATFORM_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/companies"),
    ("GET", "/api/v1/companies/{company_id}"),
    ("PUT", "/api/v1/companies/{company_id}"),
    ("POST", "/api/v1/companies/{company_id}/approve"),
    ("POST", "/api/v1/companies/{company_id}/deactivate"),
    ("POST", "/api/v1/companies/{company_id}/reactivate"),
    ("POST", "/api/v1/companies/{company_id}/reject"),
    ("GET", "/api/v1/platform/payroll-stats"),
    ("GET", "/api/v1/platform/rate-sources"),
    ("POST", "/api/v1/platform/rate-sources"),
    ("PATCH", "/api/v1/platform/rate-sources/{source_id}"),
    ("GET", "/api/v1/platform/rate-drafts"),
    ("POST", "/api/v1/platform/rate-drafts"),
    ("GET", "/api/v1/platform/rate-drafts/{draft_id}"),
    ("PUT", "/api/v1/platform/rate-drafts/{draft_id}"),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/verify"),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/approve"),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/reject"),
    ("POST", "/api/v1/payroll/statutory-rates"),
    ("DELETE", "/api/v1/payroll/statutory-rates/{rate_id}"),
    ("PUT", "/api/v1/payroll/pt-slabs"),
    ("POST", "/api/v1/payroll/tax-slabs"),
    ("GET", "/api/v1/platform/stats/activity"),
    ("GET", "/api/v1/platform/stats/companies"),
    ("GET", "/api/v1/platform/stats/overview"),
    ("GET", "/api/v1/platform/stats/payroll"),
    ("GET", "/api/v1/platform/stats/platform-health"),
    # Package 19 (S48–S50, S52): the super admin's support configuration and desk.
    ("GET", "/api/v1/platform/support/config"),
    ("PUT", "/api/v1/platform/support/config"),
    ("PUT", "/api/v1/platform/support/config/companies/{company_id}"),
    ("DELETE", "/api/v1/platform/support/config/companies/{company_id}"),
    ("POST", "/api/v1/platform/support/config/preview"),
    ("GET", "/api/v1/platform/support/tickets"),
    ("GET", "/api/v1/platform/support/tickets/{ticket_id}"),
    ("POST", "/api/v1/platform/support/tickets/{ticket_id}/messages"),
    ("PUT", "/api/v1/platform/support/tickets/{ticket_id}/status"),
    ("POST", "/api/v1/platform/support/tickets/{ticket_id}/retry"),
}

#: Platform routes guarded by ``require_platform_role(hide=True)``: a company user gets
#: 404, so the route's existence is not revealed (package 19, SETTINGS_SPEC S52).
HIDDEN_PLATFORM_ROUTES: set[tuple[str, str]] = {
    r for r in PLATFORM_ROUTES if r[1].startswith("/api/v1/platform/support/")
}

REFERENCE_READ_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/payroll/statutory-rates"),
    ("GET", "/api/v1/payroll/pt-slabs"),
    ("GET", "/api/v1/payroll/tax-slabs"),
}

AUTH_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/v1/auth/me"),
    ("GET", "/api/v1/auth/sessions"),
    ("DELETE", "/api/v1/auth/sessions/{session_id}"),
    ("GET", "/api/v1/auth/mfa"),
    ("POST", "/api/v1/auth/mfa/start"),
    ("POST", "/api/v1/auth/mfa/confirm"),
    ("POST", "/api/v1/auth/mfa/disable"),
    ("POST", "/api/v1/auth/mfa/recovery-codes"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/logout-all"),
    ("POST", "/api/v1/auth/change-password"),
    ("GET", "/api/v1/auth/workspaces"),
    ("POST", "/api/v1/auth/switch-workspace"),
}


def extract_guards_from_route(route: Any) -> set[str]:
    """Extracts guard names ('require_permission', 'require_platform_role')
    from route dependencies."""

    def _recurse(dependant: Any) -> list[str]:
        guards: list[str] = []
        if dependant.call:
            guard = getattr(dependant.call, "_guard", None)
            if guard:
                guards.append(guard)
        for sub_dep in dependant.dependencies:
            guards.extend(_recurse(sub_dep))
        return guards

    return set(_recurse(route.dependant))


def extract_roles_from_route(route: Any) -> tuple[UserRole, ...] | None:
    """Extracts the tuple of UserRole passed to require_role(...) via closure inspection."""

    def _recurse(dependant: Any) -> list[UserRole]:
        extracted: list[UserRole] = []
        if dependant.call:
            if hasattr(dependant.call, "_allowed_roles"):
                val = dependant.call._allowed_roles
                if val:
                    extracted.extend(val)
            elif hasattr(dependant.call, "__closure__") and dependant.call.__closure__:
                for cell in dependant.call.__closure__:
                    val = cell.cell_contents
                    if isinstance(val, (list, tuple, set)):
                        items = list(val)
                        if items and all(isinstance(x, UserRole) for x in items):
                            extracted.extend(items)
        for sub_dep in dependant.dependencies:
            extracted.extend(_recurse(sub_dep))
        return extracted

    roles = _recurse(route.dependant)
    if not roles:
        return None

    deduped: list[UserRole] = []
    for r in roles:
        if r not in deduped:
            deduped.append(r)
    return tuple(deduped)


POLICY: dict[tuple[str, str], Any] = {
    ("GET", "/api/v1/announcements"): AUTHENTICATED,
    ("POST", "/api/v1/announcements"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("DELETE", "/api/v1/announcements/{announcement_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("GET", "/api/v1/attendance"): AUTHENTICATED,
    ("GET", "/api/v1/attendance/calendar"): AUTHENTICATED,
    ("POST", "/api/v1/attendance/check-in"): AUTHENTICATED,
    ("POST", "/api/v1/attendance/check-out"): AUTHENTICATED,
    ("POST", "/api/v1/attendance/export"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance/export/{job_id}/download"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance/regularizations/attachments/{filename}"): AUTHENTICATED,
    ("PUT", "/api/v1/attendance/regularizations/{regularization_id}/approve"): AUTHENTICATED,
    ("DELETE", "/api/v1/attendance/{attendance_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance/{attendance_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/attendance/{attendance_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance/{attendance_id}/regularization"): AUTHENTICATED,
    ("POST", "/api/v1/attendance/{attendance_id}/regularize"): AUTHENTICATED,
    ("GET", "/api/v1/audit-logs"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/audit-logs/export"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/audit-logs/export/{job_id}/download"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/auth/activate"): PUBLIC,
    ("GET", "/api/v1/auth/activate/{token}"): PUBLIC,
    ("POST", "/api/v1/auth/change-password"): AUTHENTICATED,
    ("GET", "/api/v1/auth/check-username/{username}"): PUBLIC,
    ("POST", "/api/v1/auth/forgot-password"): PUBLIC,
    ("POST", "/api/v1/auth/login"): PUBLIC,
    ("POST", "/api/v1/auth/mfa/verify"): PUBLIC,
    ("POST", "/api/v1/auth/mfa/setup/start"): PUBLIC,
    ("POST", "/api/v1/auth/mfa/setup/confirm"): PUBLIC,
    ("POST", "/api/v1/auth/logout"): AUTHENTICATED,
    ("POST", "/api/v1/auth/logout-all"): AUTHENTICATED,
    ("GET", "/api/v1/auth/me"): AUTHENTICATED,
    ("GET", "/api/v1/auth/sessions"): AUTHENTICATED,
    ("DELETE", "/api/v1/auth/sessions/{session_id}"): AUTHENTICATED,
    ("GET", "/api/v1/auth/mfa"): AUTHENTICATED,
    ("POST", "/api/v1/auth/mfa/start"): AUTHENTICATED,
    ("POST", "/api/v1/auth/mfa/confirm"): AUTHENTICATED,
    ("POST", "/api/v1/auth/mfa/disable"): AUTHENTICATED,
    ("POST", "/api/v1/auth/mfa/recovery-codes"): AUTHENTICATED,
    ("POST", "/api/v1/auth/refresh"): PUBLIC,
    ("POST", "/api/v1/auth/reset-password"): PUBLIC,
    ("POST", "/api/v1/auth/switch-workspace"): AUTHENTICATED,
    ("GET", "/api/v1/auth/workspaces"): AUTHENTICATED,
    ("GET", "/api/v1/companies"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/companies/attendance-settings"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/companies/attendance-settings"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/companies/locations"): AUTHENTICATED,
    ("POST", "/api/v1/companies/locations"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("PUT", "/api/v1/companies/locations/{location_id}"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("DELETE", "/api/v1/companies/locations/{location_id}"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/companies/locations/{location_id}/reactivate"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/companies/locations/{location_id}/set-head-office"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("GET", "/api/v1/companies/me"): AUTHENTICATED,
    ("PUT", "/api/v1/companies/me"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/companies/me/deactivate"): ROLES(UserRole.owner),
    # 1.9: the Roles and permissions screen. HR level reads it; only owner saves.
    ("GET", "/api/v1/companies/me/permissions"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/companies/me/permissions"): ROLES(UserRole.owner),
    # Phase 2: the settings registry. Every company user may call both; each setting
    # asks the matrix itself (view to see it, its change level to change it).
    ("GET", "/api/v1/companies/me/settings"): AUTHENTICATED,
    ("GET", "/api/v1/me/contacts"): AUTHENTICATED,
    ("POST", "/api/v1/me/contacts/emails"): AUTHENTICATED,
    ("POST", "/api/v1/me/contacts/emails/{contact_id}/verify"): AUTHENTICATED,
    ("POST", "/api/v1/me/contacts/phones"): AUTHENTICATED,
    ("DELETE", "/api/v1/me/contacts/{contact_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/me/privacy"): AUTHENTICATED,
    ("GET", "/api/v1/people/celebrations"): AUTHENTICATED,
    ("PUT", "/api/v1/companies/me/settings"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/{key}/overrides"): AUTHENTICATED,
    ("PUT", "/api/v1/companies/me/settings/{key}/overrides"): AUTHENTICATED,
    ("DELETE", "/api/v1/companies/me/settings/{key}"): AUTHENTICATED,
    # Package 11: the settings engine. Same rule: in at the route, then each setting
    # asks the matrix in the service.
    ("GET", "/api/v1/companies/me/settings/search"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/effective"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/recent"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/export"): AUTHENTICATED,
    ("POST", "/api/v1/companies/me/settings/import/preview"): AUTHENTICATED,
    ("POST", "/api/v1/companies/me/settings/import/apply"): AUTHENTICATED,
    ("POST", "/api/v1/companies/me/settings/reset"): AUTHENTICATED,
    ("PUT", "/api/v1/companies/me/settings/{key}"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/{key}/effective"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/{key}/history"): AUTHENTICATED,
    ("GET", "/api/v1/companies/me/settings/{key}/impact"): AUTHENTICATED,
    ("POST", "/api/v1/companies/me/settings/{key}/overrides"): AUTHENTICATED,
    ("DELETE", "/api/v1/companies/me/settings/{key}/overrides/{override_id}"): AUTHENTICATED,
    # Phase 3: groups. HR level manages them; a manager may read them.
    ("GET", "/api/v1/groups"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("POST", "/api/v1/groups"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/groups/preview"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/groups/{group_id}"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("PUT", "/api/v1/groups/{group_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/groups/{group_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/groups/{group_id}/members"): ROLES(UserRole.hr_admin, UserRole.manager),
    # Phase 4: approval flows. HR level configures them.
    ("GET", "/api/v1/approval-forms"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/approval-flows"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/approval-flows/{flow_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/approval-flows/{flow_id}"): ROLES(UserRole.hr_admin),
    # 4.3: the approver's inbox and profile change requests: every company user may
    # call them; the engine and the service decide what each one sees and may do.
    ("GET", "/api/v1/approvals/inbox"): AUTHENTICATED,
    ("POST", "/api/v1/approvals/{request_id}/decision"): AUTHENTICATED,
    # Approval delegation (package 25 phase 3, finding 25): anyone may hand over their own
    # approvals; the company list is HR level (platform.approvals view company).
    ("GET", "/api/v1/approvals/delegations/mine"): AUTHENTICATED,
    ("POST", "/api/v1/approvals/delegations"): AUTHENTICATED,
    ("POST", "/api/v1/approvals/delegations/{delegation_id}/end"): AUTHENTICATED,
    ("GET", "/api/v1/approvals/delegations"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/profile-changes"): AUTHENTICATED,
    ("GET", "/api/v1/profile-changes"): AUTHENTICATED,
    ("POST", "/api/v1/profile-changes/{request_id}/cancel"): AUTHENTICATED,
    # Phase 8: the payroll run gate.
    ("GET", "/api/v1/payroll/overtime-policies"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/overtime-policies"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/overtime-policies/{policy_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/overtime-policies/{policy_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/raises"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/payroll/raises"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/payroll/raises/{proposal_id}"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("POST", "/api/v1/payroll/raises/{proposal_id}/cancel"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/payroll/adjustments/work-out"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/adjustments/{adjustment_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/statutory-overrides"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/statutory-overrides/{employee_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/statutory-overrides/{employee_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/holds"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/holds"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/holds/{hold_id}/release"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/adjustments"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/adjustments"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/adjustments/{adjustment_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/readiness"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/validations"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/validations/refresh"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/validations/{validation_id}/override"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/lop-summaries"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/lop-summaries"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/lop-reversals"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/lop-reversals"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/bonuses"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/bonuses"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/bonuses/{bonus_id}/action"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/recoveries"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/recoveries"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/unlock"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/payroll/runs/{run_id}/steps"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/steps/{step_key}/complete"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/summary"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/activity"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/finalize-aborted"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/steps/{step_key}/records"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/net-salary-review"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/compare/{employee_id}"): ROLES(UserRole.hr_admin),
    # WP37: rotations, assignments and day overrides are HR level; reads follow GET /shifts
    # (the roster narrows to own / team rows in the service).
    ("GET", "/api/v1/shifts/rotations"): AUTHENTICATED,
    ("POST", "/api/v1/shifts/rotations"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/shifts/rotations/{rotation_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/shifts/rotations/{rotation_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/shifts/rotation-assignments"): AUTHENTICATED,
    ("POST", "/api/v1/shifts/rotation-assignments"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/shifts/rotation-assignments/{assignment_id}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/shifts/overrides"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/shifts/overrides/{override_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/shifts/roster"): AUTHENTICATED,
    # Package 22: shift views. Grid changes: HR by default (managers when granted operate);
    # a swap decision is guarded at view (team) and the service applies the approver rule.
    ("GET", "/api/v1/shifts/roster/export"): AUTHENTICATED,
    ("POST", "/api/v1/shifts/roster/changes"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/shifts/roster/publish"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/shifts/roster/changes/{change_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/shifts/roster/changes/{change_id}/decide"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    # Package 22: the attendance report (team view) and its export (HR).
    ("GET", "/api/v1/attendance/report"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/attendance/report/day"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/attendance/report/export"): ROLES(UserRole.hr_admin),
    # Phase 7: attendance policies. HR level.
    ("POST", "/api/v1/shifts/{shift_id}/assign-department"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/leave-year/change-preview"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/leave-year/change"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/work-calendars"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/work-calendars"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/work-calendars/{calendar_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/work-calendars/{calendar_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance-policies"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/attendance-policies"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/attendance-policies/{policy_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/attendance-policies/{policy_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/attendance-policies/settle"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/attendance-policies/penalties"): ROLES(UserRole.hr_admin),
    # Phase 6: bulk import and export. HR level.
    ("GET", "/api/v1/imports/forms"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/imports/departments/template"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/imports/departments"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/imports/departments/export"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/imports/holidays/template"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/imports/holidays"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/imports/holidays/export"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/imports/employees/template"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/imports/employees"): ROLES(UserRole.hr_admin),
    # Phase 6: letters. Everyone asks for their own; HR level issues.
    ("GET", "/api/v1/letters/types"): AUTHENTICATED,
    ("POST", "/api/v1/letters"): AUTHENTICATED,
    ("GET", "/api/v1/letters"): AUTHENTICATED,
    ("POST", "/api/v1/letters/{letter_id}/cancel"): AUTHENTICATED,
    ("GET", "/api/v1/letters/{letter_id}/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/letters/requests"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/letters/requests/{letter_id}/issue"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/letters/requests/{letter_id}/reject"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/letters/issue"): ROLES(UserRole.hr_admin),
    # Phase 5: templates. HR level edits them.
    ("GET", "/api/v1/templates"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/templates/{key}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/templates/{key}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/templates/{key}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/templates/{key}/preview"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/notification-events"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/notification-events"): ROLES(UserRole.hr_admin),
    # Phase 6
    ("GET", "/api/v1/departments/tree"): AUTHENTICATED,
    ("GET", "/api/v1/companies/notice-period-defaults"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/companies/notice-period-defaults"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/companies/register"): PUBLIC,
    ("POST", "/api/v1/companies/workspaces"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/companies/{company_id}"): ROLES(UserRole.super_admin),
    ("PUT", "/api/v1/companies/{company_id}"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/companies/{company_id}/approve"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/companies/{company_id}/deactivate"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/companies/{company_id}/reactivate"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/companies/{company_id}/reject"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/dashboard"): AUTHENTICATED,
    ("GET", "/api/v1/departments"): AUTHENTICATED,
    ("POST", "/api/v1/departments"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/departments/{department_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/departments/{department_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/departments/{department_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/documents/{employee_id}"): AUTHENTICATED,
    ("GET", "/api/v1/documents/{employee_id}"): AUTHENTICATED,
    ("GET", "/api/v1/documents/{employee_id}/{document_id}/download"): AUTHENTICATED,
    ("DELETE", "/api/v1/documents/{employee_id}/{document_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/employees"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("POST", "/api/v1/employees"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/employees/clearance-queue"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.owner
    ),
    ("GET", "/api/v1/employees/managers/search"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/employees/me"): AUTHENTICATED,
    ("POST", "/api/v1/employees/me/pan/reveal"): AUTHENTICATED,
    ("GET", "/api/v1/employees/resignations"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("POST", "/api/v1/employees/bulk/deactivate"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/employees/bulk/reactivate"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/employees/bulk/resend-invite"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/employees/export"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("GET", "/api/v1/employees/export/{job_id}/download"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("POST", "/api/v1/employees/{employee_id}/reactivate"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/employees/{employee_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/employees/{employee_id}"): AUTHENTICATED,
    ("GET", "/api/v1/employees/{employee_id}/clearance-checklist"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("PUT", "/api/v1/employees/{employee_id}/clearance-checklist/{item_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("GET", "/api/v1/performance/questions"): AUTHENTICATED,
    ("POST", "/api/v1/performance/questions"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/performance/questions/order"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PATCH", "/api/v1/performance/questions/{question_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/performance/questions/{question_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/cycles/{id}/config"): AUTHENTICATED,
    ("PUT", "/api/v1/performance/cycles/{id}/config"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/cycles/{id}/participants"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/cycles/{id}/answers"): AUTHENTICATED,
    ("GET", "/api/v1/performance/cycles/{id}/answers/{employee_id}"): AUTHENTICATED,
    ("GET", "/api/v1/employee-fields"): AUTHENTICATED,
    ("PATCH", "/api/v1/employee-fields/standard/{field_key}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/employee-fields/custom"): ROLES(UserRole.hr_admin),
    ("PATCH", "/api/v1/employee-fields/custom/{field_id}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/employee-fields/sections"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/employee-fields/order"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/people-lists/{kind}"): AUTHENTICATED,
    ("POST", "/api/v1/people-lists/{kind}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/people-lists/{kind}/order"): ROLES(UserRole.hr_admin),
    ("PATCH", "/api/v1/people-lists/{kind}/{item_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/people-lists/{kind}/{item_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/clearance-checklist"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/clearance-checklist"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/clearance-checklist/{item_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/employees/exit-reasons"): AUTHENTICATED,
    ("GET", "/api/v1/employees/reports/attrition"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/employees/{employee_id}/career-history"): AUTHENTICATED,
    ("GET", "/api/v1/employees/nationality-options"): AUTHENTICATED,
    ("GET", "/api/v1/employees/{employee_id}/nationality"): AUTHENTICATED,
    ("GET", "/api/v1/employees/org-chart"): AUTHENTICATED,
    ("GET", "/api/v1/employees/{employee_id}/probation-decisions"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("PUT", "/api/v1/employees/{employee_id}"): AUTHENTICATED,
    ("POST", "/api/v1/employees/{employee_id}/pan/reveal"): AUTHENTICATED,
    ("GET", "/api/v1/employees/{employee_id}/{section}"): AUTHENTICATED,
    ("POST", "/api/v1/employees/{employee_id}/{section}"): AUTHENTICATED,
    ("PUT", "/api/v1/employees/{employee_id}/{section}/{entry_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/employees/{employee_id}/{section}/{entry_id}"): AUTHENTICATED,
    ("POST", "/api/v1/employees/{employee_id}/education/{entry_id}/verify"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/education/{entry_id}/unverify"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/experience/{entry_id}/verify"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/experience/{entry_id}/unverify"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/employees/{employee_id}/fnf"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/employees/fnf-cases"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/assets"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/assets"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/assets/{asset_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/assets/{asset_id}/issue"): ROLES(UserRole.owner),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/return"): ROLES(UserRole.owner),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/waive"): ROLES(UserRole.owner),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/fnf-override"): ROLES(UserRole.owner),
    ("GET", "/api/v1/assets/employees/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.owner
    ),
    ("POST", "/api/v1/assets/checklist-items/{item_id}/suppress"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/assets/checklist-items/{item_id}/suppress"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/assets/checklist-items/suppressions"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # Package 6
    ("GET", "/api/v1/assets/categories"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/assets/categories"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/assets/categories/{category_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/assets/heads"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("GET", "/api/v1/assets/my"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("GET", "/api/v1/assets/my/returns"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/submit-return"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("GET", "/api/v1/assets/returns/inbox"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("POST", "/api/v1/assets/returns/{return_id}/respond"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee, UserRole.owner
    ),
    ("GET", "/api/v1/assets/damages"): ROLES(UserRole.owner),
    ("GET", "/api/v1/assets/damages/{damage_id}"): ROLES(UserRole.owner),
    ("POST", "/api/v1/assets/damages/{damage_id}/charge"): ROLES(UserRole.owner),
    ("POST", "/api/v1/assets/damages/{damage_id}/waive"): ROLES(UserRole.owner),
    ("GET", "/api/v1/performance/kras"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/kras"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("DELETE", "/api/v1/performance/kras/{kra_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/skills"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/skills"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("DELETE", "/api/v1/performance/skills/{skill_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/competencies"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/competencies"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("DELETE", "/api/v1/performance/competencies/{competency_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/potential-bands"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/performance/potential-bands"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/nine-box"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/employees/{employee_id}/fnf/clearance"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/resend-invite"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/resignation"): AUTHENTICATED,
    ("POST", "/api/v1/employees/{employee_id}/resignation/withdraw"): AUTHENTICATED,
    ("PUT", "/api/v1/employees/{employee_id}/resignation/approve"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/terminate"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/employees/{employee_id}/toggle-active"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/employees/{employee_id}/probation-decision"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/files/download/{file_id}"): PUBLIC,
    ("POST", "/api/v1/files/upload"): AUTHENTICATED,
    ("GET", "/api/v1/files/{file_id}/url"): AUTHENTICATED,
    ("GET", "/api/v1/holidays"): AUTHENTICATED,
    ("POST", "/api/v1/holidays"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/holidays/import-regional"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/holidays/regional-preview"): AUTHENTICATED,
    ("GET", "/api/v1/holidays/regions"): AUTHENTICATED,
    ("DELETE", "/api/v1/holidays/{holiday_id}"): ROLES(UserRole.hr_admin),
    # WP38: edit, copy a year, optional holidays (take / cancel own; HR lists all).
    ("PUT", "/api/v1/holidays/{holiday_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/holidays/copy-year"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/holidays/optional"): AUTHENTICATED,
    ("POST", "/api/v1/holidays/{holiday_id}/take"): AUTHENTICATED,
    ("GET", "/api/v1/holidays/optional/claims"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/holidays/optional/claims/{claim_id}"): AUTHENTICATED,
    ("GET", "/api/v1/industry-presets"): PUBLIC,
    ("GET", "/api/v1/jobs/{job_id}"): AUTHENTICATED,
    ("GET", "/api/v1/leave-types"): AUTHENTICATED,
    ("POST", "/api/v1/leave-types"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/leave-types/{leave_type_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/leaves"): AUTHENTICATED,
    ("POST", "/api/v1/leaves"): AUTHENTICATED,
    ("GET", "/api/v1/leaves/balance/{employee_id}"): AUTHENTICATED,
    ("POST", "/api/v1/leaves/balances/seed"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/leaves/{leave_id}"): AUTHENTICATED,
    ("GET", "/api/v1/leaves/{leave_id}"): AUTHENTICATED,
    # 4.6: the service decides (plain employees are refused there, with the same message a
    # manager outside the reporting chain gets), so the route itself only needs a login.
    ("PUT", "/api/v1/leaves/{leave_id}"): AUTHENTICATED,
    ("GET", "/api/v1/notifications"): AUTHENTICATED,
    ("GET", "/api/v1/notifications/quiet-hours"): AUTHENTICATED,
    ("PUT", "/api/v1/notifications/read-all"): AUTHENTICATED,
    ("PUT", "/api/v1/notifications/{notification_id}/read"): AUTHENTICATED,
    # 5.2: the one shared country and state list; any logged-in user may read it.
    ("GET", "/api/v1/regions"): AUTHENTICATED,
    # 5.8: anonymous per-month payroll totals across companies, for the platform only.
    ("GET", "/api/v1/platform/payroll-stats"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/stats/activity"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/stats/companies"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/stats/overview"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/stats/payroll"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/stats/platform-health"): ROLES(UserRole.super_admin),
    # 5.9: platform rate updates. Every route is super_admin only: sources the daily check
    # reads, and drafts that are filled in, verified and approved (only approval changes rates).
    ("GET", "/api/v1/platform/rate-sources"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/rate-sources"): ROLES(UserRole.super_admin),
    ("PATCH", "/api/v1/platform/rate-sources/{source_id}"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/rate-drafts"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/rate-drafts"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/rate-drafts/{draft_id}"): ROLES(UserRole.super_admin),
    ("PUT", "/api/v1/platform/rate-drafts/{draft_id}"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/verify"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/approve"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/rate-drafts/{draft_id}/reject"): ROLES(UserRole.super_admin),
    # 5.8: company payroll routes refuse a super admin (require_permission since phase 1);
    # the roles below are the whole decision. Platform data (statutory rates, PT
    # slabs, tax slabs) is the exception and still lets super_admin in.
    ("POST", "/api/v1/payroll/employees/{employee_id}/assign"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/employees/{employee_id}/salary"): AUTHENTICATED,
    # 5.3: the service decides (own, owner, HR admin), a manager is refused there.
    ("GET", "/api/v1/payroll/employees/{employee_id}/salary-history"): AUTHENTICATED,
    # 5.8: an employee keeps their own bank details; owner and HR admin keep anyone's. The
    # service decides (a manager and other employees are refused there).
    ("GET", "/api/v1/payroll/bank-account/me"): AUTHENTICATED,
    ("POST", "/api/v1/payroll/bank-account/me/reveal"): AUTHENTICATED,
    ("PUT", "/api/v1/payroll/bank-account/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/employees/{employee_id}/bank-account"): AUTHENTICATED,
    ("POST", "/api/v1/payroll/employees/{employee_id}/bank-account/reveal"): AUTHENTICATED,
    ("PUT", "/api/v1/payroll/employees/{employee_id}/bank-account"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me/unreleased"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me/structure"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me/recoveries"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me/{payroll_item_id}/explain"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/me/{payroll_item_id}/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/payslips/{employee_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/payslips/{employee_id}/{payroll_item_id}/pdf"): ROLES(
        UserRole.hr_admin
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/tax-worksheet/me/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/tax-worksheet/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/{employee_id}/pdf"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/payroll/annual-earnings/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/annual-earnings/me/export"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/annual-earnings/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # Payslip and letter templates (Settings, Payroll): HR-level only.
    ("GET", "/api/v1/payroll/document-templates"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/document-templates/{kind}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/document-templates/{kind}/{layout}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/document-templates/{kind}/{layout}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/default"): ROLES(
        UserRole.hr_admin
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/preview"): ROLES(
        UserRole.hr_admin
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/preview-data"): ROLES(
        UserRole.hr_admin
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/enabled"): ROLES(UserRole.hr_admin),
    # WP44: an employee's statutory numbers: their own, or HR for anyone.
    ("GET", "/api/v1/payroll/employees/{employee_id}/pf-settings"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/employees/{employee_id}/pf-settings"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/statutory-ids/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/statutory-ids/{employee_id}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/statutory-ids/{employee_id}"): ROLES(UserRole.hr_admin),
    # Payroll letters: an employee's own (when the company allows the kind), and HR for anyone.
    ("GET", "/api/v1/payroll/letters/portal"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/letters/me/revisions"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/letters/me/revisions/{salary_id}/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/letters/me/bonuses"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/letters/me/bonuses/{adjustment_id}/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/revisions"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/revisions/{salary_id}/pdf"): ROLES(
        UserRole.hr_admin
    ),
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/bonuses"): ROLES(UserRole.hr_admin),
    (
        "GET",
        "/api/v1/payroll/letters/employees/{employee_id}/bonuses/{adjustment_id}/pdf",
    ): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/final-settlement/pdf"): ROLES(
        UserRole.hr_admin
    ),
    ("GET", "/api/v1/payroll/salary-certificate/me"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/salary-certificate/me/pdf"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/salary-certificate/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/payroll/salary-certificate/{employee_id}/pdf"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/payroll/statutory-rates"): ROLES(UserRole.hr_admin, UserRole.super_admin),
    ("POST", "/api/v1/payroll/statutory-rates"): ROLES(UserRole.super_admin),
    ("DELETE", "/api/v1/payroll/statutory-rates/{rate_id}"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/payroll/pt-slabs"): ROLES(UserRole.hr_admin, UserRole.super_admin),
    ("PUT", "/api/v1/payroll/pt-slabs"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/payroll/reimbursements"): AUTHENTICATED,
    ("POST", "/api/v1/payroll/reimbursements"): AUTHENTICATED,
    # Decided in the service (reporting chain, HR-level): an employee and a manager outside
    # the chain get the same refusal, as in 4.3 and 4.6.
    ("PUT", "/api/v1/payroll/reimbursements/{id}"): AUTHENTICATED,
    ("POST", "/api/v1/payroll/reimbursements/{id}/withdraw"): AUTHENTICATED,
    # Claimant, approvers (reporting chain) and HR-level: decided in the service.
    ("GET", "/api/v1/payroll/reimbursements/{id}/receipt"): AUTHENTICATED,
    ("GET", "/api/v1/payroll/runs"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/payroll/runs"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/runs/{id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{id}/approve"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{id}/preview"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/outcome"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/register"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/dashboard"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/dashboard/rows"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/payslips"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/payslips/channels"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/release"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/hold"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/deliver"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/generate"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/outcome/{component}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/pending"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/batches"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): ROLES(UserRole.hr_admin),
    ("PATCH", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}/mark-paid"): ROLES(
        UserRole.hr_admin
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}/statement"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{id}/unlock-attendance"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/payroll/runs/{id}/lock-attendance"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/payroll/runs/{id}/send-payslips"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/runs/{id}/payments"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/runs/{id}/payments"): ROLES(UserRole.hr_admin),
    # 5.8: owner and HR admin only (owner is added by the role dependency); the file is built
    # from the payment lines saved at approval.
    ("GET", "/api/v1/payroll/runs/{id}/payment-file"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/statutory-config"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/statutory-config"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/structures"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/payroll/structures"): ROLES(UserRole.hr_admin),
    # WP40: the structures to offer for one employee (who assigns salaries).
    ("GET", "/api/v1/payroll/structures/for-employee/{employee_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/payroll/structures/{structure_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/structures/{structure_id}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/payroll/structures/{structure_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/payroll/tax-slabs"): ROLES(UserRole.hr_admin, UserRole.super_admin),
    ("POST", "/api/v1/payroll/tax-slabs"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/performance/cycles"): AUTHENTICATED,
    ("POST", "/api/v1/performance/cycles"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/performance/cycles/{id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/goals"): AUTHENTICATED,
    ("GET", "/api/v1/performance/goals/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee
    ),
    ("POST", "/api/v1/performance/goals/{goal_id}/manager-review"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/performance/goals/{goal_id}/self-review"): AUTHENTICATED,
    ("GET", "/api/v1/performance/goals/{goal_id}/reviews"): AUTHENTICATED,
    ("GET", "/api/v1/performance/reviews/{id}"): AUTHENTICATED,
    ("POST", "/api/v1/performance/reviews/{id}/reopen"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/performance/goals/{id}"): AUTHENTICATED,
    ("PUT", "/api/v1/performance/goals/{id}/progress"): AUTHENTICATED,
    ("GET", "/api/v1/performance/goals/{id}/history"): AUTHENTICATED,
    ("POST", "/api/v1/performance/goals/{id}/send-for-approval"): AUTHENTICATED,
    ("POST", "/api/v1/performance/goals/{id}/approve"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("POST", "/api/v1/performance/goals/{id}/reject"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("GET", "/api/v1/performance/pips"): AUTHENTICATED,
    ("POST", "/api/v1/performance/pips"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/performance/pips/active/{employee_id}"): AUTHENTICATED,
    ("POST", "/api/v1/performance/pips/{pip_id}/activate"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/extend"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("GET", "/api/v1/performance/pips/{pip_id}/check-ins"): AUTHENTICATED,
    ("POST", "/api/v1/performance/pips/{pip_id}/check-ins"): AUTHENTICATED,
    ("POST", "/api/v1/performance/pips/{pip_id}/evaluate"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/separation-decision"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/performance/report"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/performance/summary/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager, UserRole.employee
    ),
    ("GET", "/api/v1/performance/summaries"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("POST", "/api/v1/performance/summary/{employee_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/projects"): AUTHENTICATED,
    ("GET", "/api/v1/projects/settings"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("PUT", "/api/v1/projects/settings"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/statuses"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/statuses"): ROLES(UserRole.owner),
    ("DELETE", "/api/v1/projects/statuses/{status_id}"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/layouts"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/layouts"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/layouts/{layout_id}"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/projects/templates"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/templates"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/{project_id}/task-lists"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/{project_id}/task-lists"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("DELETE", "/api/v1/projects/task-lists/{task_list_id}"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/projects/{project_id}/tasks/subtask"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/projects/tasks/{task_id}/transition"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("DELETE", "/api/v1/projects/tasks/{task_id}/hierarchy"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("GET", "/api/v1/projects/tasks/{task_id}/timeline"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/projects/{project_id}/dashboard-summary"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/projects"): ROLES(UserRole.owner, UserRole.hr_admin, UserRole.manager),
    ("DELETE", "/api/v1/projects/milestones/{milestone_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/milestones/{milestone_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/projects/tasks/{task_id}"): AUTHENTICATED,
    ("GET", "/api/v1/projects/tasks/{task_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/tasks/{task_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/tasks/{task_id}/reorder"): AUTHENTICATED,
    ("GET", "/api/v1/projects/tasks/{task_id}/comments"): AUTHENTICATED,
    ("POST", "/api/v1/projects/tasks/{task_id}/comments"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/tasks/{task_id}/comments/{comment_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/projects/tasks/{task_id}/comments/{comment_id}"): AUTHENTICATED,
    ("GET", "/api/v1/projects/time-entries"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time-entries"): AUTHENTICATED,
    ("DELETE", "/api/v1/projects/time-entries/{entry_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/time-entries/{entry_id}"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time-entries/{entry_id}/approve"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("DELETE", "/api/v1/projects/{project_id}"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/projects/{project_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/projects/{project_id}"): ROLES(
        UserRole.owner, UserRole.hr_admin, UserRole.manager
    ),
    ("GET", "/api/v1/projects/{project_id}/documents"): AUTHENTICATED,
    ("POST", "/api/v1/projects/{project_id}/documents"): AUTHENTICATED,
    ("DELETE", "/api/v1/projects/{project_id}/documents/{document_id}"): AUTHENTICATED,
    ("GET", "/api/v1/projects/{project_id}/documents/{document_id}/download"): AUTHENTICATED,
    ("GET", "/api/v1/projects/{project_id}/members"): AUTHENTICATED,
    ("POST", "/api/v1/projects/{project_id}/members"): ROLES(
        UserRole.owner, UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/projects/{project_id}/members/from-group"): ROLES(
        UserRole.owner, UserRole.hr_admin, UserRole.manager
    ),
    ("DELETE", "/api/v1/projects/{project_id}/members/{employee_id}"): ROLES(
        UserRole.owner, UserRole.hr_admin, UserRole.manager
    ),
    ("PUT", "/api/v1/projects/{project_id}/members/{employee_id}/rate"): ROLES(
        UserRole.owner, UserRole.hr_admin, UserRole.manager
    ),
    ("GET", "/api/v1/projects/{project_id}/milestones"): AUTHENTICATED,
    ("POST", "/api/v1/projects/{project_id}/milestones"): AUTHENTICATED,
    ("GET", "/api/v1/projects/{project_id}/summary"): AUTHENTICATED,
    ("GET", "/api/v1/projects/{project_id}/tasks"): AUTHENTICATED,
    ("POST", "/api/v1/projects/{project_id}/tasks"): AUTHENTICATED,
    ("GET", "/api/v1/projects/time/timer"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/timer/start"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/timer/pause"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/timer/resume"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/timer/stop"): AUTHENTICATED,
    ("GET", "/api/v1/projects/time/weekly-grid"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/weekly-grid"): AUTHENTICATED,
    ("POST", "/api/v1/projects/time/weekly-grid/copy-previous"): AUTHENTICATED,
    ("GET", "/api/v1/projects/time/utilization"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/time/utilization/rebalance"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("GET", "/api/v1/projects/time/plan-vs-actual"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/projects/issues"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/issues"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/client-users"): ROLES(UserRole.owner),
    ("POST", "/api/v1/projects/client-users/{client_user_id}/deactivate"): ROLES(UserRole.owner),
    ("POST", "/api/v1/projects/client-users/{client_user_id}/projects"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/portal/projects"): AUTHENTICATED,
    ("GET", "/api/v1/projects/portal/projects/{project_id}/tasks"): AUTHENTICATED,
    ("GET", "/api/v1/projects/portal/projects/{project_id}/milestones"): AUTHENTICATED,
    ("GET", "/api/v1/projects/{project_id}/gantt"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/{project_id}/dependencies"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/projects/{project_id}/baselines"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/projects/{project_id}/baselines"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("POST", "/api/v1/projects/workflow-rules"): ROLES(UserRole.owner),
    ("GET", "/api/v1/projects/workflow-rules"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/api/v1/search"): AUTHENTICATED,
    ("GET", "/api/v1/shifts"): AUTHENTICATED,
    ("POST", "/api/v1/shifts"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/shifts/assigned/{employee_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/shifts/assignments/{assignment_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/shifts/{shift_id}"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/shifts/{shift_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/shifts/{shift_id}/assign"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/users/administrators"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("PATCH", "/api/v1/users/{user_id}/role"): ROLES(UserRole.owner, UserRole.hr_admin),
    ("GET", "/health"): PUBLIC,
    ("GET", "/api/v1/chat/threads"): AUTHENTICATED,
    ("GET", "/api/v1/chat/unread-count"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/members"): AUTHENTICATED,
    ("DELETE", "/api/v1/chat/threads/{thread_id}/members/{employee_id}"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/leave"): AUTHENTICATED,
    ("GET", "/api/v1/chat/settings"): AUTHENTICATED,
    ("PUT", "/api/v1/chat/settings"): AUTHENTICATED,
    ("GET", "/api/v1/chat/threads/{thread_id}/messages"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/messages"): AUTHENTICATED,
    ("PUT", "/api/v1/chat/threads/{thread_id}/messages/{message_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/chat/threads/{thread_id}/messages/{message_id}"): AUTHENTICATED,
    ("GET", "/api/v1/chat/people"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/messages/upload"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/read"): AUTHENTICATED,
    ("POST", "/api/v1/chat/threads/{thread_id}/typing"): AUTHENTICATED,
    ("GET", "/api/v1/chat/attachments/{attachment_id}/link"): AUTHENTICATED,
    ("GET", "/api/v1/chat/stream"): AUTHENTICATED,
    ("GET", "/api/v1/saved-views"): AUTHENTICATED,
    ("POST", "/api/v1/saved-views"): AUTHENTICATED,
    ("PATCH", "/api/v1/saved-views/{view_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/saved-views/{view_id}"): AUTHENTICATED,
    ("PUT", "/api/v1/saved-views/{view_id}/company-default"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("DELETE", "/api/v1/saved-views/{view_id}/company-default"): ROLES(
        UserRole.owner, UserRole.hr_admin
    ),
    ("POST", "/api/v1/saved-views/export"): AUTHENTICATED,
    ("GET", "/api/v1/dashboard-layouts/{dashboard_type}"): AUTHENTICATED,
    ("PUT", "/api/v1/dashboard-layouts/{dashboard_type}"): AUTHENTICATED,
    ("GET", "/api/v1/calendar-events"): AUTHENTICATED,
    ("GET", "/api/v1/calendar-events/reminders"): AUTHENTICATED,
    ("POST", "/api/v1/calendar-events"): AUTHENTICATED,
    ("PATCH", "/api/v1/calendar-events/{event_id}"): AUTHENTICATED,
    ("DELETE", "/api/v1/calendar-events/{event_id}"): AUTHENTICATED,
    ("GET", "/api/v1/performance/templates"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/templates"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/templates/{template_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/performance/templates/{template_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/templates/{template_id}/duplicate"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/sections"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/sections"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/reviewer-levels"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/reviewer-levels"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/rating-bands"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/rating-bands"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/weights"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/weights"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/multi-rater-types"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/multi-rater-types"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("PUT", "/api/v1/performance/multi-rater-types/{type_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/performance/multi-rater-types/{type_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/cycles/{cycle_id}/raters"): AUTHENTICATED,
    ("POST", "/api/v1/performance/cycles/{cycle_id}/raters"): AUTHENTICATED,
    ("DELETE", "/api/v1/performance/raters/{rater_assignment_id}"): AUTHENTICATED,
    ("POST", "/api/v1/performance/raters/{rater_assignment_id}/decline"): AUTHENTICATED,
    ("GET", "/api/v1/performance/my-appraisal"): AUTHENTICATED,
    ("POST", "/api/v1/performance/templates/{template_id}/calculate-score"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/cycles/{cycle_id}/publish"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # Package 10: running an appraisal cycle.
    ("GET", "/api/v1/performance/appraisal-cycles"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/appraisal-cycles"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/performance/appraisal-cycles/criteria-fields"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PATCH", "/api/v1/performance/appraisal-cycles/{cycle_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/submit"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/start"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/monitor"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/roster"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/roster"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("DELETE", "/api/v1/performance/appraisal-cycles/{cycle_id}/roster/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/reviewers"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/reviewers/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/hike-budget"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/approve"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/budget-status"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/normalization"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/normalization/{employee_id}"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/publish"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/approvals"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-forms/{form_id}/approve"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/appraisal-forms/{form_id}/return"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # The forms: who may write which one is decided in the service (Rule 9: 404).
    ("GET", "/api/v1/performance/my-reviews"): AUTHENTICATED,
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}"): (
        AUTHENTICATED
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}"): (
        AUTHENTICATED
    ),
    (
        "POST",
        "/api/v1/performance/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}/submit",
    ): AUTHENTICATED,
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/extension-request"): AUTHENTICATED,
    ("GET", "/api/v1/performance/team-dashboard"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    # Package 12: Continuous Review, Shared Library, Skills, Feedback, Extensions
    ("GET", "/api/v1/performance/continuous-reviews/programs"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/continuous-reviews/programs"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/continuous-reviews/programs/{program_id}/generate"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/continuous-reviews/checkins"): AUTHENTICATED,
    ("GET", "/api/v1/performance/continuous-reviews/checkins/{checkin_id}"): AUTHENTICATED,
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/self-review",
    ): AUTHENTICATED,
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/reviewer-response",
    ): ROLES(UserRole.hr_admin, UserRole.owner, UserRole.manager),
    ("POST", "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/publish"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/extensions",
    ): AUTHENTICATED,
    ("GET", "/api/v1/performance/continuous-reviews/extensions"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/continuous-reviews/extensions/{extension_id}/decide"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/libraries/{kind}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/libraries/{kind}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/libraries/{kind}/import"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/libraries/{kind}/{item_id}/tag"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/libraries/{kind}/for-employee/{employee_id}"): AUTHENTICATED,
    ("POST", "/api/v1/performance/skills/assign"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/skills/{employee_skill_id}/upgrade"): AUTHENTICATED,
    ("POST", "/api/v1/performance/skills/upgrades/{request_id}/decide"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("POST", "/api/v1/performance/skills/{employee_skill_id}/downgrade"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    ("GET", "/api/v1/performance/skills/{employee_skill_id}/history"): AUTHENTICATED,
    ("GET", "/api/v1/performance/skills/matrix"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/performance/feedback"): AUTHENTICATED,
    ("GET", "/api/v1/performance/feedback/employee/{employee_id}"): AUTHENTICATED,
    ("GET", "/api/v1/performance/employees/{employee_id}/overview"): ROLES(
        UserRole.hr_admin, UserRole.owner, UserRole.manager
    ),
    ("GET", "/api/v1/performance/my-data/appraisal-tab-visible"): AUTHENTICATED,
    ("POST", "/api/v1/performance/review-extensions/{cycle_id}"): AUTHENTICATED,
    ("POST", "/api/v1/performance/review-extensions/{extension_id}/decide"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # Package 19: company support tickets (platform.support: owner and HR admin).
    ("GET", "/api/v1/support/categories"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/support/tickets"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("GET", "/api/v1/support/tickets/{ticket_id}"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/support/tickets"): ROLES(UserRole.hr_admin, UserRole.owner),
    ("POST", "/api/v1/support/tickets/{ticket_id}/messages"): ROLES(
        UserRole.hr_admin, UserRole.owner
    ),
    # Package 19: the super admin's support configuration and desk (S52).
    ("GET", "/api/v1/platform/support/config"): ROLES(UserRole.super_admin),
    ("PUT", "/api/v1/platform/support/config"): ROLES(UserRole.super_admin),
    ("PUT", "/api/v1/platform/support/config/companies/{company_id}"): ROLES(UserRole.super_admin),
    ("DELETE", "/api/v1/platform/support/config/companies/{company_id}"): ROLES(
        UserRole.super_admin
    ),
    ("POST", "/api/v1/platform/support/config/preview"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/support/tickets"): ROLES(UserRole.super_admin),
    ("GET", "/api/v1/platform/support/tickets/{ticket_id}"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/support/tickets/{ticket_id}/messages"): ROLES(UserRole.super_admin),
    ("PUT", "/api/v1/platform/support/tickets/{ticket_id}/status"): ROLES(UserRole.super_admin),
    ("POST", "/api/v1/platform/support/tickets/{ticket_id}/retry"): ROLES(UserRole.super_admin),
    # Package 21: onboarding. hr.onboarding: owner and HR operate company-wide, a manager
    # views their team; hr.onboarding_invite and hr.onboarding_setup: owner and HR only.
    ("GET", "/api/v1/onboarding/config"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/onboarding/candidates"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("POST", "/api/v1/onboarding/candidates"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/onboarding/candidates/{candidate_id}"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("PATCH", "/api/v1/onboarding/candidates/{candidate_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/candidates/{candidate_id}/withdraw"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/candidates/{candidate_id}/convert"): ROLES(UserRole.hr_admin),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/verify",
    ): ROLES(UserRole.hr_admin, UserRole.manager),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/reject",
    ): ROLES(UserRole.hr_admin, UserRole.manager),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/upload",
    ): ROLES(UserRole.hr_admin),
    (
        "GET",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/file",
    ): ROLES(UserRole.hr_admin, UserRole.manager),
    ("GET", "/api/v1/onboarding/tasks"): ROLES(UserRole.hr_admin, UserRole.manager),
    ("PUT", "/api/v1/onboarding/tasks/{task_id}/status"): ROLES(
        UserRole.hr_admin, UserRole.manager
    ),
    ("POST", "/api/v1/onboarding/invites"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/onboarding/invites"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/invites/{invite_id}/cancel"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/onboarding/invite-templates"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/invite-templates/preview"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/invite-templates"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/onboarding/invite-templates/{template_id}"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/invite-templates/{template_id}/default"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/onboarding/invite-templates/{template_id}"): ROLES(UserRole.hr_admin),
    ("GET", "/api/v1/onboarding/task-templates"): ROLES(UserRole.hr_admin),
    ("POST", "/api/v1/onboarding/task-templates"): ROLES(UserRole.hr_admin),
    ("PUT", "/api/v1/onboarding/task-templates/{template_id}"): ROLES(UserRole.hr_admin),
    ("DELETE", "/api/v1/onboarding/task-templates/{template_id}"): ROLES(UserRole.hr_admin),
    # The candidate's own pre-joining form: no account yet, the invite secret in the body.
    ("POST", "/api/v1/onboarding/join/view"): PUBLIC,
    ("POST", "/api/v1/onboarding/join/details"): PUBLIC,
    ("POST", "/api/v1/onboarding/join/upload"): PUBLIC,
}
