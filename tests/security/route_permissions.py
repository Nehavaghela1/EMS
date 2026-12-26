"""What every company route requires from the permission matrix.

Seeded by ``scripts/derive_permissions.py`` in package 1.2 and kept whole: it is
the frozen record of all 219 company routes. A route switched to
``require_permission`` must carry exactly the requirement recorded here, and the
equivalence test pins the count at 219 routes x 4 roles = 876 cells.

Company routes added after phase 1 have no old guard to be equivalent to. They go
in ``ADDED_ROUTE_PERMISSIONS`` instead, so the 876-cell proof stays exactly the
proof it was, and every company route is still recorded in one of the two maps.
"""

from app.core.permissions import RouteRequirement
from app.modules.identity.models import PermissionLevel, PermissionScope

ROUTE_PERMISSIONS: dict[tuple[str, str], RouteRequirement] = {
    ("GET", "/api/v1/announcements"): RouteRequirement(
        "platform.announcements", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/announcements"): RouteRequirement(
        "platform.announcements", PermissionLevel.operate, PermissionScope.team
    ),
    ("DELETE", "/api/v1/announcements/{announcement_id}"): RouteRequirement(
        "platform.announcements", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/attendance"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/attendance/calendar"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/attendance/check-in"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/attendance/check-out"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/attendance/export"): RouteRequirement(
        "time_leave.attendance_export", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance/export/{job_id}/download"): RouteRequirement(
        "time_leave.attendance_export", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance/regularizations/attachments/{filename}"): RouteRequirement(
        "time_leave.regularization", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/attendance/regularizations/{regularization_id}/approve"): RouteRequirement(
        "time_leave.regularization", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/attendance/{attendance_id}"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance/{attendance_id}"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/attendance/{attendance_id}"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance/{attendance_id}/regularization"): RouteRequirement(
        "time_leave.regularization", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/attendance/{attendance_id}/regularize"): RouteRequirement(
        "time_leave.regularization", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/audit-logs"): RouteRequirement(
        "platform.audit_logs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/audit-logs/export"): RouteRequirement(
        "platform.audit_logs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/audit-logs/export/{job_id}/download"): RouteRequirement(
        "platform.audit_logs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/attendance-settings"): RouteRequirement(
        "company.attendance_settings", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/companies/attendance-settings"): RouteRequirement(
        "company.attendance_settings", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/locations"): RouteRequirement(
        "company.locations", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/companies/locations"): RouteRequirement(
        "company.locations", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/companies/locations/{location_id}"): RouteRequirement(
        "company.locations", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/companies/locations/{location_id}"): RouteRequirement(
        "company.locations", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/companies/locations/{location_id}/reactivate"): RouteRequirement(
        "company.locations", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/companies/locations/{location_id}/set-head-office"): RouteRequirement(
        "company.locations", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/me"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/companies/me"): RouteRequirement(
        "company.profile", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/companies/me/deactivate"): RouteRequirement(
        "company.lifecycle", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/notice-period-defaults"): RouteRequirement(
        "company.notice_period", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/companies/notice-period-defaults"): RouteRequirement(
        "company.notice_period", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/companies/workspaces"): RouteRequirement(
        "company.workspaces", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/dashboard"): RouteRequirement(
        "platform.dashboard", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/departments"): RouteRequirement(
        "hr.departments", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/departments"): RouteRequirement(
        "hr.departments", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/departments/{department_id}"): RouteRequirement(
        "hr.departments", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/departments/{department_id}"): RouteRequirement(
        "hr.departments", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/departments/{department_id}"): RouteRequirement(
        "hr.departments", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/documents/{employee_id}"): RouteRequirement(
        "hr.employee_documents", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/documents/{employee_id}"): RouteRequirement(
        "hr.employee_documents", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/documents/{employee_id}/{document_id}"): RouteRequirement(
        "hr.employee_documents", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/documents/{employee_id}/{document_id}/download"): RouteRequirement(
        "hr.employee_documents", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/employees"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.team
    ),
    ("POST", "/api/v1/employees"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/bulk/deactivate"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/bulk/reactivate"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/bulk/resend-invite"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/clearance-queue"): RouteRequirement(
        "hr.clearance", PermissionLevel.view, PermissionScope.team
    ),
    ("POST", "/api/v1/employees/export"): RouteRequirement(
        "hr.employee_export", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/employees/export/{job_id}/download"): RouteRequirement(
        "hr.employee_export", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/employees/managers/search"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/employees/me"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/employees/me/pan/reveal"): RouteRequirement(
        "hr.pan", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/employees/resignations"): RouteRequirement(
        "hr.resignations", PermissionLevel.view, PermissionScope.team
    ),
    ("DELETE", "/api/v1/employees/{employee_id}"): RouteRequirement(
        "hr.employee_edit", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/{employee_id}"): RouteRequirement(
        "hr.employee_edit", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/employees/{employee_id}"): RouteRequirement(
        "hr.employee_edit", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/employees/{employee_id}/education/{entry_id}/unverify"): RouteRequirement(
        "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/education/{entry_id}/verify"): RouteRequirement(
        "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/experience/{entry_id}/unverify"): RouteRequirement(
        "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/experience/{entry_id}/verify"): RouteRequirement(
        "hr.profile_verification", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/{employee_id}/fnf"): RouteRequirement(
        "hr.fnf", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/employees/{employee_id}/fnf/clearance"): RouteRequirement(
        "hr.clearance", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/employees/{employee_id}/pan/reveal"): RouteRequirement(
        "hr.pan", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/employees/{employee_id}/probation-decision"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/reactivate"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/resend-invite"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/resignation"): RouteRequirement(
        "hr.resignation_submit", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/employees/{employee_id}/resignation/approve"): RouteRequirement(
        "hr.resignations", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/employees/{employee_id}/resignation/withdraw"): RouteRequirement(
        "hr.resignation_submit", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/employees/{employee_id}/terminate"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/employees/{employee_id}/toggle-active"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/{employee_id}/{section}"): RouteRequirement(
        "hr.profile_sections", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/employees/{employee_id}/{section}"): RouteRequirement(
        "hr.profile_sections", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/employees/{employee_id}/{section}/{entry_id}"): RouteRequirement(
        "hr.profile_sections", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/employees/{employee_id}/{section}/{entry_id}"): RouteRequirement(
        "hr.profile_sections", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/files/upload"): RouteRequirement(
        "platform.files", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/files/{file_id}/url"): RouteRequirement(
        "platform.files", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/holidays"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/holidays"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/holidays/import-regional"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/holidays/regional-preview"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/holidays/regions"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    ("DELETE", "/api/v1/holidays/{holiday_id}"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/jobs/{job_id}"): RouteRequirement(
        "platform.jobs", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/leave-types"): RouteRequirement(
        "time_leave.leave_types", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/leave-types"): RouteRequirement(
        "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/leave-types/{leave_type_id}"): RouteRequirement(
        "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/leaves"): RouteRequirement(
        "time_leave.leaves", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/leaves"): RouteRequirement(
        "time_leave.leaves", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/leaves/balance/{employee_id}"): RouteRequirement(
        "time_leave.leave_balances", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/leaves/balances/seed"): RouteRequirement(
        "time_leave.leave_balances", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/leaves/{leave_id}"): RouteRequirement(
        "time_leave.leaves", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/leaves/{leave_id}"): RouteRequirement(
        "time_leave.leaves", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/leaves/{leave_id}"): RouteRequirement(
        "time_leave.leaves", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/notifications"): RouteRequirement(
        "platform.notifications", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/notifications/read-all"): RouteRequirement(
        "platform.notifications", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/notifications/{notification_id}/read"): RouteRequirement(
        "platform.notifications", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/annual-earnings/me"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/annual-earnings/me/export"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/annual-earnings/{employee_id}"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/bank-account/me"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/payroll/bank-account/me"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/payroll/bank-account/me/reveal"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/payroll/employees/{employee_id}/assign"): RouteRequirement(
        "payroll.salary", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/employees/{employee_id}/bank-account"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/payroll/employees/{employee_id}/bank-account"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/payroll/employees/{employee_id}/bank-account/reveal"): RouteRequirement(
        "payroll.bank_accounts", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/employees/{employee_id}/salary"): RouteRequirement(
        "payroll.salary", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/employees/{employee_id}/salary-history"): RouteRequirement(
        "payroll.salary", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/me"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/me/{payroll_item_id}/pdf"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/{employee_id}"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/payslips/{employee_id}/{payroll_item_id}/pdf"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/reimbursements"): RouteRequirement(
        "payroll.reimbursements", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/payroll/reimbursements"): RouteRequirement(
        "payroll.reimbursements", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/payroll/reimbursements/{id}"): RouteRequirement(
        "payroll.reimbursements", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/reimbursements/{id}/receipt"): RouteRequirement(
        "payroll.reimbursements", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/payroll/reimbursements/{id}/withdraw"): RouteRequirement(
        "payroll.reimbursements", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/runs"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/runs/{id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/approve"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/lock-attendance"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{id}/payment-file"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{id}/payments"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/payments"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/send-payslips"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/unlock-attendance"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/salary-certificate/me"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/salary-certificate/me/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/salary-certificate/{employee_id}"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/salary-certificate/{employee_id}/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/statutory-config"): RouteRequirement(
        "payroll.statutory_config", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/statutory-config"): RouteRequirement(
        "payroll.statutory_config", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/structures"): RouteRequirement(
        "payroll.structures", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/structures"): RouteRequirement(
        "payroll.structures", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/structures/{structure_id}"): RouteRequirement(
        "payroll.structures", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/structures/{structure_id}"): RouteRequirement(
        "payroll.structures", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/structures/{structure_id}"): RouteRequirement(
        "payroll.structures", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/me"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/me/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/{employee_id}"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/tax-worksheet/{employee_id}/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/cycles"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/cycles"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/cycles/{id}"): RouteRequirement(
        "performance.cycles", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/goals"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/goals/{employee_id}"): RouteRequirement(
        "performance.goals", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/goals/{goal_id}/manager-review"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/goals/{goal_id}/reviews"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/goals/{goal_id}/self-review"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/performance/goals/{id}"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/goals/{id}/approve"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/goals/{id}/history"): RouteRequirement(
        "performance.goals", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/performance/goals/{id}/progress"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/goals/{id}/reject"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/performance/goals/{id}/send-for-approval"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/pips"): RouteRequirement(
        "performance.pips", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/pips"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/pips/active/{employee_id}"): RouteRequirement(
        "performance.pips", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/activate"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/pips/{pip_id}/check-ins"): RouteRequirement(
        "performance.pips", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/check-ins"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/evaluate"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/extend"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/performance/pips/{pip_id}/separation-decision"): RouteRequirement(
        "performance.pips", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/report"): RouteRequirement(
        "performance.summaries", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/reviews/{id}"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/reviews/{id}/reopen"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/summaries"): RouteRequirement(
        "performance.summaries", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/summary/{employee_id}"): RouteRequirement(
        "performance.summaries", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/summary/{employee_id}"): RouteRequirement(
        "performance.summaries", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/projects"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.team
    ),
    ("DELETE", "/api/v1/projects/milestones/{milestone_id}"): RouteRequirement(
        "projects.milestones", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/milestones/{milestone_id}"): RouteRequirement(
        "projects.milestones", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/projects/tasks/{task_id}"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/tasks/{task_id}"): RouteRequirement(
        "projects.tasks", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/tasks/{task_id}"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/tasks/{task_id}/comments"): RouteRequirement(
        "projects.task_comments", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/tasks/{task_id}/comments"): RouteRequirement(
        "projects.task_comments", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/projects/tasks/{task_id}/comments/{comment_id}"): RouteRequirement(
        "projects.task_comments", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/tasks/{task_id}/comments/{comment_id}"): RouteRequirement(
        "projects.task_comments", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/tasks/{task_id}/reorder"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/time-entries"): RouteRequirement(
        "projects.time_entries", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time-entries"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/projects/time-entries/{entry_id}"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/time-entries/{entry_id}"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time-entries/{entry_id}/approve"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.team
    ),
    ("DELETE", "/api/v1/projects/{project_id}"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/{project_id}"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/projects/{project_id}"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/projects/{project_id}/documents"): RouteRequirement(
        "projects.documents", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/{project_id}/documents"): RouteRequirement(
        "projects.documents", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/projects/{project_id}/documents/{document_id}"): RouteRequirement(
        "projects.documents", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/{project_id}/documents/{document_id}/download"): RouteRequirement(
        "projects.documents", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/{project_id}/members"): RouteRequirement(
        "projects.members", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/{project_id}/members"): RouteRequirement(
        "projects.members", PermissionLevel.operate, PermissionScope.team
    ),
    ("DELETE", "/api/v1/projects/{project_id}/members/{employee_id}"): RouteRequirement(
        "projects.members", PermissionLevel.operate, PermissionScope.team
    ),
    ("PUT", "/api/v1/projects/{project_id}/members/{employee_id}/rate"): RouteRequirement(
        "projects.members", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/projects/{project_id}/milestones"): RouteRequirement(
        "projects.milestones", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/{project_id}/milestones"): RouteRequirement(
        "projects.milestones", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/{project_id}/summary"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/{project_id}/tasks"): RouteRequirement(
        "projects.tasks", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/{project_id}/tasks"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/regions"): RouteRequirement(
        "platform.regions", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/search"): RouteRequirement(
        "platform.search", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/shifts"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/shifts"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/shifts/assigned/{employee_id}"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/shifts/assignments/{assignment_id}"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/shifts/{shift_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/shifts/{shift_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/shifts/{shift_id}/assign"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/users/administrators"): RouteRequirement(
        "identity.users", PermissionLevel.view, PermissionScope.company
    ),
    ("PATCH", "/api/v1/users/{user_id}/role"): RouteRequirement(
        "identity.users", PermissionLevel.operate, PermissionScope.company
    ),
}


#: Company routes added after phase 1 (package 1.9 on). Not part of the 876 proof.
ADDED_ROUTE_PERMISSIONS: dict[tuple[str, str], RouteRequirement] = {
    ("GET", "/api/v1/projects/settings"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/projects/settings"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/statuses"): RouteRequirement(
        "projects.tasks", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/statuses"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/projects/statuses/{status_id}"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/layouts"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/layouts"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/layouts/{layout_id}"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/templates"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/templates"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/{project_id}/task-lists"): RouteRequirement(
        "projects.tasks", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/{project_id}/task-lists"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/projects/task-lists/{task_list_id}"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/{project_id}/tasks/subtask"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/tasks/{task_id}/transition"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/projects/tasks/{task_id}/hierarchy"): RouteRequirement(
        "projects.tasks", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/tasks/{task_id}/timeline"): RouteRequirement(
        "projects.tasks", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/{project_id}/dashboard-summary"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/{project_id}/members/from-group"): RouteRequirement(
        "projects.members", PermissionLevel.operate, PermissionScope.team
    ),
    # Package 14 — Projects Time, Timer, Utilization, Plan vs Actual, Issues
    ("GET", "/api/v1/projects/time/timer"): RouteRequirement(
        "projects.time_entries", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/timer/start"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/timer/pause"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/timer/resume"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/timer/stop"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/time/weekly-grid"): RouteRequirement(
        "projects.time_entries", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/weekly-grid"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/projects/time/weekly-grid/copy-previous"): RouteRequirement(
        "projects.time_entries", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/time/utilization"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/time/utilization/rebalance"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/time/plan-vs-actual"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/issues"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/issues"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.company
    ),
    # Package 15 — Client Portal
    ("POST", "/api/v1/projects/client-users"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/client-users/{client_user_id}/deactivate"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/client-users/{client_user_id}/projects"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/portal/projects"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/portal/projects/{project_id}/tasks"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/projects/portal/projects/{project_id}/milestones"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.own
    ),
    # Package 16 — Gantt & Workflow Rules
    ("GET", "/api/v1/projects/{project_id}/gantt"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/{project_id}/dependencies"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/{project_id}/baselines"): RouteRequirement(
        "projects.projects", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/{project_id}/baselines"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/projects/workflow-rules"): RouteRequirement(
        "projects.projects", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/projects/workflow-rules"): RouteRequirement(
        "projects.projects", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/me/permissions"): RouteRequirement(
        "company.permissions", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/companies/me/permissions"): RouteRequirement(
        "company.permissions", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/companies/me/settings"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/companies/me/settings"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/companies/me/settings/{key}/overrides"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/companies/me/settings/{key}/overrides"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    ("DELETE", "/api/v1/companies/me/settings/{key}"): RouteRequirement(
        "company.profile", PermissionLevel.view, PermissionScope.own
    ),
    # Package 11: the settings engine (each setting's own key is asked in the service).
    **{
        route: RouteRequirement("company.profile", PermissionLevel.view, PermissionScope.own)
        for route in (
            ("GET", "/api/v1/companies/me/settings/search"),
            ("GET", "/api/v1/companies/me/settings/effective"),
            ("GET", "/api/v1/companies/me/settings/recent"),
            ("GET", "/api/v1/companies/me/settings/export"),
            ("POST", "/api/v1/companies/me/settings/import/preview"),
            ("POST", "/api/v1/companies/me/settings/import/apply"),
            ("POST", "/api/v1/companies/me/settings/reset"),
            ("PUT", "/api/v1/companies/me/settings/{key}"),
            ("GET", "/api/v1/companies/me/settings/{key}/effective"),
            ("GET", "/api/v1/companies/me/settings/{key}/history"),
            ("GET", "/api/v1/companies/me/settings/{key}/impact"),
            ("POST", "/api/v1/companies/me/settings/{key}/overrides"),
            ("DELETE", "/api/v1/companies/me/settings/{key}/overrides/{override_id}"),
        )
    },
    ("GET", "/api/v1/groups"): RouteRequirement(
        "hr.groups", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/me/contacts"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/me/contacts/emails"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/me/contacts/emails/{contact_id}/verify"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/me/contacts/phones"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("DELETE", "/api/v1/me/contacts/{contact_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/me/privacy"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/people/celebrations"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/groups"): RouteRequirement(
        "hr.groups", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/groups/preview"): RouteRequirement(
        "hr.groups", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/groups/{group_id}"): RouteRequirement(
        "hr.groups", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/groups/{group_id}"): RouteRequirement(
        "hr.groups", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/groups/{group_id}"): RouteRequirement(
        "hr.groups", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/groups/{group_id}/members"): RouteRequirement(
        "hr.groups", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/approval-forms"): RouteRequirement(
        "platform.approvals", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/approval-flows"): RouteRequirement(
        "platform.approvals", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/approval-flows/{flow_id}"): RouteRequirement(
        "platform.approvals", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/approval-flows/{flow_id}"): RouteRequirement(
        "platform.approvals", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/approvals/inbox"): RouteRequirement(
        "platform.approval_inbox", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/approvals/{request_id}/decision"): RouteRequirement(
        "platform.approval_inbox", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/approvals/delegations/mine"): RouteRequirement(
        "platform.approval_inbox", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/approvals/delegations"): RouteRequirement(
        "platform.approvals", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/approvals/delegations"): RouteRequirement(
        "platform.approval_inbox", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/approvals/delegations/{delegation_id}/end"): RouteRequirement(
        "platform.approval_inbox", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/profile-changes"): RouteRequirement(
        "hr.profile_changes", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/profile-changes"): RouteRequirement(
        "hr.profile_changes", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/profile-changes/{request_id}/cancel"): RouteRequirement(
        "hr.profile_changes", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/templates"): RouteRequirement(
        "platform.templates", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/templates/{key}"): RouteRequirement(
        "platform.templates", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/templates/{key}"): RouteRequirement(
        "platform.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/templates/{key}"): RouteRequirement(
        "platform.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/templates/{key}/preview"): RouteRequirement(
        "platform.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/notification-events"): RouteRequirement(
        "platform.notifications_config", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/notification-events"): RouteRequirement(
        "platform.notifications_config", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/departments/tree"): RouteRequirement(
        "hr.departments", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/letters/types"): RouteRequirement(
        "hr.letters", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/letters"): RouteRequirement(
        "hr.letters", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/letters"): RouteRequirement(
        "hr.letters", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/letters/{letter_id}/cancel"): RouteRequirement(
        "hr.letters", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/letters/{letter_id}/pdf"): RouteRequirement(
        "hr.letters", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/letters/requests"): RouteRequirement(
        "hr.letters_issue", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/letters/requests/{letter_id}/issue"): RouteRequirement(
        "hr.letters_issue", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/letters/requests/{letter_id}/reject"): RouteRequirement(
        "hr.letters_issue", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/letters/issue"): RouteRequirement(
        "hr.letters_issue", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/org-chart"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/employees/{employee_id}/probation-decisions"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/employees/{employee_id}/career-history"): RouteRequirement(
        "hr.employee_edit", PermissionLevel.view, PermissionScope.own
    ),
    # Work prompt 32: nationality, read under route 22's own / team / company reach.
    ("GET", "/api/v1/employees/nationality-options"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/employees/{employee_id}/nationality"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/imports/forms"): RouteRequirement(
        "platform.import_export", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/imports/departments/template"): RouteRequirement(
        "hr.import_departments", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/imports/departments"): RouteRequirement(
        "hr.import_departments", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/imports/departments/export"): RouteRequirement(
        "hr.export_departments", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/imports/holidays/template"): RouteRequirement(
        "time_leave.import_holidays", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/imports/holidays"): RouteRequirement(
        "time_leave.import_holidays", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/imports/holidays/export"): RouteRequirement(
        "time_leave.export_holidays", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/imports/employees/template"): RouteRequirement(
        "hr.import_employees", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/imports/employees"): RouteRequirement(
        "hr.import_employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/exit-reasons"): RouteRequirement(
        "hr.employee_edit", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/employees/reports/attrition"): RouteRequirement(
        "hr.attrition_report", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/{employee_id}/clearance-checklist"): RouteRequirement(
        "hr.clearance", PermissionLevel.view, PermissionScope.team
    ),
    ("PUT", "/api/v1/employees/{employee_id}/clearance-checklist/{item_id}"): RouteRequirement(
        "hr.clearance", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/clearance-checklist"): RouteRequirement(
        "hr.clearance_checklist", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/clearance-checklist"): RouteRequirement(
        "hr.clearance_checklist", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/clearance-checklist/{item_id}"): RouteRequirement(
        "hr.clearance_checklist", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/questions"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/questions"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/questions/order"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("PATCH", "/api/v1/performance/questions/{question_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/questions/{question_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/cycles/{id}/config"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/performance/cycles/{id}/config"): RouteRequirement(
        "performance.cycles", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/cycles/{id}/participants"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/cycles/{id}/answers"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/cycles/{id}/answers/{employee_id}"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/employee-fields"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.view, PermissionScope.company
    ),
    ("PATCH", "/api/v1/employee-fields/standard/{field_key}"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/employee-fields/custom"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.configure, PermissionScope.company
    ),
    ("PATCH", "/api/v1/employee-fields/custom/{field_id}"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/employee-fields/sections"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/employee-fields/order"): RouteRequirement(
        "hr.employee_fields", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/people-lists/{kind}"): RouteRequirement(
        "hr.people_lists", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/people-lists/{kind}"): RouteRequirement(
        "hr.people_lists", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/people-lists/{kind}/order"): RouteRequirement(
        "hr.people_lists", PermissionLevel.configure, PermissionScope.company
    ),
    ("PATCH", "/api/v1/people-lists/{kind}/{item_id}"): RouteRequirement(
        "hr.people_lists", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/people-lists/{kind}/{item_id}"): RouteRequirement(
        "hr.people_lists", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance-policies"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/attendance-policies"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/attendance-policies/{policy_id}"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/attendance-policies/{policy_id}"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/attendance-policies/settle"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/attendance-policies/penalties"): RouteRequirement(
        "time_leave.attendance_policies", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/work-calendars"): RouteRequirement(
        "time_leave.work_calendars", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/work-calendars"): RouteRequirement(
        "time_leave.work_calendars", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/work-calendars/{calendar_id}"): RouteRequirement(
        "time_leave.work_calendars", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/work-calendars/{calendar_id}"): RouteRequirement(
        "time_leave.work_calendars", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/leave-year/change-preview"): RouteRequirement(
        "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/leave-year/change"): RouteRequirement(
        "time_leave.leave_types", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/shifts/{shift_id}/assign-department"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/readiness"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/employees/fnf-cases"): RouteRequirement(
        "hr.fnf", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/validations"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/validations/refresh"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/validations/{validation_id}/override"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/adjustments"): RouteRequirement(
        "payroll.adjustments", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/adjustments"): RouteRequirement(
        "payroll.adjustments", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/adjustments/{adjustment_id}"): RouteRequirement(
        "payroll.adjustments", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/holds"): RouteRequirement(
        "payroll.holds", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/holds"): RouteRequirement(
        "payroll.holds", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/holds/{hold_id}/release"): RouteRequirement(
        "payroll.holds", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/statutory-overrides"): RouteRequirement(
        "payroll.statutory_overrides", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/statutory-overrides/{employee_id}"): RouteRequirement(
        "payroll.statutory_overrides", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/statutory-overrides/{employee_id}"): RouteRequirement(
        "payroll.statutory_overrides", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/adjustments/work-out"): RouteRequirement(
        "payroll.adjustments", PermissionLevel.operate, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/adjustments/{adjustment_id}"): RouteRequirement(
        "payroll.adjustments", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/raises"): RouteRequirement(
        "payroll.raises", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/payroll/raises"): RouteRequirement(
        "payroll.raises", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/payroll/raises/{proposal_id}"): RouteRequirement(
        "payroll.raises", PermissionLevel.view, PermissionScope.team
    ),
    ("POST", "/api/v1/payroll/raises/{proposal_id}/cancel"): RouteRequirement(
        "payroll.raises", PermissionLevel.operate, PermissionScope.team
    ),
    ("GET", "/api/v1/payroll/overtime-policies"): RouteRequirement(
        "payroll.overtime", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/overtime-policies"): RouteRequirement(
        "payroll.overtime", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/overtime-policies/{policy_id}"): RouteRequirement(
        "payroll.overtime", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/overtime-policies/{policy_id}"): RouteRequirement(
        "payroll.overtime", PermissionLevel.configure, PermissionScope.company
    ),
    # WP37: shift rotation, roster and day overrides.
    ("GET", "/api/v1/shifts/rotations"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/shifts/rotations"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/shifts/rotations/{rotation_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/shifts/rotations/{rotation_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/shifts/rotation-assignments"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/shifts/rotation-assignments"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/shifts/rotation-assignments/{assignment_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/shifts/overrides"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/shifts/overrides/{override_id}"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/shifts/roster"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.view, PermissionScope.own
    ),
    # Package 22 (O35-O41): the four shift views read the roster; its grid changes it.
    ("GET", "/api/v1/shifts/roster/export"): RouteRequirement(
        "time_leave.shifts", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/shifts/roster/changes"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/shifts/roster/publish"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.team
    ),
    ("DELETE", "/api/v1/shifts/roster/changes/{change_id}"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/shifts/roster/changes/{change_id}/decide"): RouteRequirement(
        "time_leave.shift_assignments", PermissionLevel.view, PermissionScope.team
    ),
    # Package 22 (O42-O48): the HR attendance report. HR sees the company, a manager the
    # team; the export is the attendance export grant.
    ("GET", "/api/v1/attendance/report"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/attendance/report/day"): RouteRequirement(
        "time_leave.attendance", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/attendance/report/export"): RouteRequirement(
        "time_leave.attendance_export", PermissionLevel.operate, PermissionScope.company
    ),
    # WP38: holidays edit, copy a year, optional holidays.
    ("PUT", "/api/v1/holidays/{holiday_id}"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/holidays/copy-year"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/holidays/optional"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/holidays/{holiday_id}/take"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/holidays/optional/claims"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/holidays/optional/claims/{claim_id}"): RouteRequirement(
        "time_leave.holidays", PermissionLevel.view, PermissionScope.own
    ),
    # WP40: salary structures that fit an employee.
    ("GET", "/api/v1/payroll/structures/for-employee/{employee_id}"): RouteRequirement(
        "payroll.salary", PermissionLevel.operate, PermissionScope.company
    ),
    # Payslip and letter templates, payroll letters and the employee portal.
    ("GET", "/api/v1/payroll/document-templates"): RouteRequirement(
        "payroll.documents", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/document-templates/{kind}"): RouteRequirement(
        "payroll.documents", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/document-templates/{kind}/{layout}"): RouteRequirement(
        "payroll.documents", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/document-templates/{kind}/{layout}"): RouteRequirement(
        "payroll.documents", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/employees/{employee_id}/pf-settings"): RouteRequirement(
        "payroll.salary", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/employees/{employee_id}/pf-settings"): RouteRequirement(
        "payroll.salary", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/statutory-ids/me"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/statutory-ids/{employee_id}"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/statutory-ids/{employee_id}"): RouteRequirement(
        "payroll.salary", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/enabled"): RouteRequirement(
        "payroll.documents", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/default"): RouteRequirement(
        "payroll.documents", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/preview"): RouteRequirement(
        "payroll.documents", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/document-templates/{kind}/{layout}/preview-data"): (
        RouteRequirement("payroll.documents", PermissionLevel.view, PermissionScope.company)
    ),
    ("GET", "/api/v1/payroll/letters/portal"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/letters/me/revisions"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/letters/me/revisions/{salary_id}/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/letters/me/bonuses"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/letters/me/bonuses/{adjustment_id}/pdf"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/revisions"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    (
        "GET",
        "/api/v1/payroll/letters/employees/{employee_id}/revisions/{salary_id}/pdf",
    ): RouteRequirement("payroll.statements", PermissionLevel.view, PermissionScope.company),
    ("GET", "/api/v1/payroll/letters/employees/{employee_id}/bonuses"): RouteRequirement(
        "payroll.statements", PermissionLevel.view, PermissionScope.company
    ),
    (
        "GET",
        "/api/v1/payroll/letters/employees/{employee_id}/bonuses/{adjustment_id}/pdf",
    ): RouteRequirement("payroll.statements", PermissionLevel.view, PermissionScope.company),
    (
        "GET",
        "/api/v1/payroll/letters/employees/{employee_id}/final-settlement/pdf",
    ): RouteRequirement("payroll.statements", PermissionLevel.view, PermissionScope.company),
    ("GET", "/api/v1/assets"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/assets"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("PUT", "/api/v1/assets/{asset_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/assets/{asset_id}/issue"): RouteRequirement(
        "hr.asset_assign", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/return"): RouteRequirement(
        "hr.asset_assign", PermissionLevel.operate, PermissionScope.team
    ),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/waive"): RouteRequirement(
        "hr.asset_waive", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/fnf-override"): RouteRequirement(
        "hr.asset_recovery", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/assets/employees/{employee_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.team
    ),
    ("POST", "/api/v1/assets/checklist-items/{item_id}/suppress"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/assets/checklist-items/{item_id}/suppress"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/assets/checklist-items/suppressions"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.company
    ),
    # Package 6: categories, the return and damage flow.
    ("GET", "/api/v1/assets/categories"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/assets/categories"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("PUT", "/api/v1/assets/categories/{category_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/assets/heads"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/assets/my"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/assets/my/returns"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/assets/assignments/{assignment_id}/submit-return"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/assets/returns/inbox"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/assets/returns/{return_id}/respond"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/assets/damages"): RouteRequirement(
        "hr.asset_damage_recovery", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/assets/damages/{damage_id}"): RouteRequirement(
        "hr.asset_damage_recovery", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/assets/damages/{damage_id}/charge"): RouteRequirement(
        "hr.asset_damage_recovery", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/assets/damages/{damage_id}/waive"): RouteRequirement(
        "hr.asset_waive", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/kras"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/kras"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/kras/{kra_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/skills"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/skills"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/skills/{skill_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/competencies"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/competencies"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/competencies/{competency_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/potential-bands"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/potential-bands"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/nine-box"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/chat/threads"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/chat/unread-count"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/members"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("DELETE", "/api/v1/chat/threads/{thread_id}/members/{employee_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/leave"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/chat/settings"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/chat/settings"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/chat/threads/{thread_id}/messages"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/messages"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/chat/threads/{thread_id}/messages/{message_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/saved-views"): RouteRequirement(
        "platform.saved_views", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/saved-views"): RouteRequirement(
        "platform.saved_views", PermissionLevel.operate, PermissionScope.own
    ),
    ("PATCH", "/api/v1/saved-views/{view_id}"): RouteRequirement(
        "platform.saved_views", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/saved-views/{view_id}"): RouteRequirement(
        "platform.saved_views", PermissionLevel.operate, PermissionScope.own
    ),
    # Package 20: the company default view is configured company-wide; the export is
    # the caller's own list, masked server-side.
    ("PUT", "/api/v1/saved-views/{view_id}/company-default"): RouteRequirement(
        "platform.company_views", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/saved-views/{view_id}/company-default"): RouteRequirement(
        "platform.company_views", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/saved-views/export"): RouteRequirement(
        "platform.list_export", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/dashboard-layouts/{dashboard_type}"): RouteRequirement(
        "platform.dashboard_layouts", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/dashboard-layouts/{dashboard_type}"): RouteRequirement(
        "platform.dashboard_layouts", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/calendar-events"): RouteRequirement(
        "platform.calendar", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/calendar-events/reminders"): RouteRequirement(
        "platform.calendar", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/calendar-events"): RouteRequirement(
        "platform.calendar", PermissionLevel.operate, PermissionScope.own
    ),
    ("PATCH", "/api/v1/calendar-events/{event_id}"): RouteRequirement(
        "platform.calendar", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/calendar-events/{event_id}"): RouteRequirement(
        "platform.calendar", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/chat/threads/{thread_id}/messages/{message_id}"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    # Package 7: chat rebuild.
    ("GET", "/api/v1/chat/people"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/messages/upload"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/read"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/chat/threads/{thread_id}/typing"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/chat/attachments/{attachment_id}/link"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/chat/stream"): RouteRequirement(
        "hr.employees", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/templates"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/templates"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/templates/{template_id}"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/templates/{template_id}"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/templates/{template_id}/duplicate"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/sections"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/sections"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/reviewer-levels"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/reviewer-levels"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/rating-bands"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/rating-bands"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/templates/{template_id}/weights"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/templates/{template_id}/weights"): RouteRequirement(
        "performance.templates", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/multi-rater-types"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/multi-rater-types"): RouteRequirement(
        "performance.multirater", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/multi-rater-types/{type_id}"): RouteRequirement(
        "performance.multirater", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/performance/multi-rater-types/{type_id}"): RouteRequirement(
        "performance.multirater", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/cycles/{cycle_id}/raters"): RouteRequirement(
        "performance.goals", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/cycles/{cycle_id}/raters"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("DELETE", "/api/v1/performance/raters/{rater_assignment_id}"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/raters/{rater_assignment_id}/decline"): RouteRequirement(
        "performance.goals", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/my-appraisal"): RouteRequirement(
        "performance.goals", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/templates/{template_id}/calculate-score"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/cycles/{cycle_id}/publish"): RouteRequirement(
        "performance.publish", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/lop-summaries"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/payroll/lop-summaries"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/lop-reversals"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/lop-reversals"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/bonuses"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/bonuses"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/bonuses/{bonus_id}/action"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/recoveries"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/recoveries"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/unlock"): RouteRequirement(
        "payroll.runs", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/steps"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/steps/{step_key}/complete"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{id}/preview"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/payslips"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/payslips/channels"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/release"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/hold"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/deliver"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/payslips/generate"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/payslips/me/unreleased"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/me/structure"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/me/recoveries"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/payslips/me/{payroll_item_id}/explain"): RouteRequirement(
        "payroll.payslips", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/payroll/dashboard"): RouteRequirement(
        "payroll.dashboard", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/dashboard/rows"): RouteRequirement(
        "payroll.dashboard", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/register"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/outcome"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/outcome/{component}"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/pending"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/batches"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("PATCH", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("DELETE", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}/mark-paid"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/batches/{batch_id}/statement"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/steps/{step_key}/records"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/activity"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/payroll/runs/{run_id}/finalize-aborted"): RouteRequirement(
        "payroll.runs", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/summary"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/net-salary-review"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/payroll/runs/{run_id}/compare/{employee_id}"): RouteRequirement(
        "payroll.runs", PermissionLevel.view, PermissionScope.company
    ),
    # Package 10: running an appraisal cycle.
    **{
        (m, f"/api/v1/performance/appraisal-cycles{p}"): RouteRequirement(
            "performance.cycles", lvl, PermissionScope.company
        )
        for m, p, lvl in (
            ("GET", "", PermissionLevel.view),
            ("POST", "", PermissionLevel.configure),
            ("GET", "/criteria-fields", PermissionLevel.view),
            ("GET", "/{cycle_id}", PermissionLevel.view),
            ("PATCH", "/{cycle_id}", PermissionLevel.configure),
            ("POST", "/{cycle_id}/submit", PermissionLevel.configure),
            ("POST", "/{cycle_id}/start", PermissionLevel.configure),
            ("GET", "/{cycle_id}/monitor", PermissionLevel.view),
            ("GET", "/{cycle_id}/approvals", PermissionLevel.configure),
        )
    },
    **{
        (m, f"/api/v1/performance/appraisal-cycles/{{cycle_id}}{p}"): RouteRequirement(
            "performance.assignment", lvl, PermissionScope.company
        )
        for m, p, lvl in (
            ("GET", "/roster", PermissionLevel.view),
            ("POST", "/roster", PermissionLevel.configure),
            ("DELETE", "/roster/{employee_id}", PermissionLevel.configure),
            ("GET", "/reviewers", PermissionLevel.view),
            ("PUT", "/reviewers/{employee_id}", PermissionLevel.configure),
        )
    },
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/hike-budget"): RouteRequirement(
        "performance.hike", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes"): RouteRequirement(
        "performance.hike", PermissionLevel.operate, PermissionScope.team
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/{employee_id}"): (
        RouteRequirement("performance.hike", PermissionLevel.operate, PermissionScope.team)
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/approve"): RouteRequirement(
        "performance.hike", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/hikes/budget-status"): (
        RouteRequirement("performance.hike", PermissionLevel.configure, PermissionScope.company)
    ),
    ("GET", "/api/v1/performance/appraisal-cycles/{cycle_id}/normalization"): RouteRequirement(
        "performance.normalization", PermissionLevel.view, PermissionScope.company
    ),
    ("PUT", "/api/v1/performance/appraisal-cycles/{cycle_id}/normalization/{employee_id}"): (
        RouteRequirement(
            "performance.normalization", PermissionLevel.configure, PermissionScope.company
        )
    ),
    ("POST", "/api/v1/performance/appraisal-cycles/{cycle_id}/publish"): RouteRequirement(
        "performance.publish", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/appraisal-forms/{form_id}/approve"): RouteRequirement(
        "performance.cycles", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/appraisal-forms/{form_id}/return"): RouteRequirement(
        "performance.cycles", PermissionLevel.configure, PermissionScope.company
    ),
    **{
        (m, f"/api/v1/performance{p}"): RouteRequirement(
            "performance.reviews", PermissionLevel.operate, PermissionScope.own
        )
        for m, p in (
            ("GET", "/my-reviews"),
            ("GET", "/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}"),
            ("PUT", "/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}"),
            ("POST", "/appraisal-cycles/{cycle_id}/forms/{form_type}/{employee_id}/submit"),
            ("POST", "/appraisal-cycles/{cycle_id}/extension-request"),
        )
    },
    ("GET", "/api/v1/performance/team-dashboard"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.team
    ),
    # Package 12: Continuous Review, Shared Library, Skills, Feedback, Extensions
    ("GET", "/api/v1/performance/continuous-reviews/programs"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/continuous-reviews/programs"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/programs/{program_id}/generate",
    ): RouteRequirement("performance.cycles", PermissionLevel.operate, PermissionScope.company),
    ("GET", "/api/v1/performance/continuous-reviews/checkins"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/continuous-reviews/checkins/{checkin_id}"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/self-review",
    ): RouteRequirement("performance.reviews", PermissionLevel.operate, PermissionScope.own),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/reviewer-response",
    ): RouteRequirement("performance.reviews", PermissionLevel.operate, PermissionScope.team),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/publish",
    ): RouteRequirement("performance.publish", PermissionLevel.operate, PermissionScope.company),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/checkins/{checkin_id}/extensions",
    ): RouteRequirement("performance.reviews", PermissionLevel.operate, PermissionScope.own),
    ("GET", "/api/v1/performance/continuous-reviews/extensions"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    (
        "POST",
        "/api/v1/performance/continuous-reviews/extensions/{extension_id}/decide",
    ): RouteRequirement("performance.cycles", PermissionLevel.operate, PermissionScope.company),
    ("GET", "/api/v1/performance/libraries/{kind}"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/libraries/{kind}"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/libraries/{kind}/import"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/libraries/{kind}/{item_id}/tag"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    (
        "GET",
        "/api/v1/performance/libraries/{kind}/for-employee/{employee_id}",
    ): RouteRequirement("performance.reviews", PermissionLevel.view, PermissionScope.own),
    ("POST", "/api/v1/performance/skills/assign"): RouteRequirement(
        "performance.assignment", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/skills/{employee_skill_id}/upgrade"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/skills/upgrades/{request_id}/decide"): RouteRequirement(
        "performance.assignment", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/skills/{employee_skill_id}/downgrade"): RouteRequirement(
        "performance.assignment", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/performance/skills/{employee_skill_id}/history"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/skills/matrix"): RouteRequirement(
        "performance.cycles", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/performance/feedback"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/feedback/employee/{employee_id}"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/performance/employees/{employee_id}/overview"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.team
    ),
    ("GET", "/api/v1/performance/my-data/appraisal-tab-visible"): RouteRequirement(
        "performance.reviews", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/review-extensions/{cycle_id}"): RouteRequirement(
        "performance.reviews", PermissionLevel.operate, PermissionScope.own
    ),
    ("POST", "/api/v1/performance/review-extensions/{extension_id}/decide"): RouteRequirement(
        "performance.cycles", PermissionLevel.operate, PermissionScope.company
    ),
    # Package 19 (S46, S51): the company admin's support tickets. Reading is view, raising
    # and replying is operate; both company-wide (the company's tickets, not one person's).
    ("GET", "/api/v1/support/categories"): RouteRequirement(
        "platform.support", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/support/tickets"): RouteRequirement(
        "platform.support", PermissionLevel.view, PermissionScope.company
    ),
    ("GET", "/api/v1/support/tickets/{ticket_id}"): RouteRequirement(
        "platform.support", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/support/tickets"): RouteRequirement(
        "platform.support", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/support/tickets/{ticket_id}/messages"): RouteRequirement(
        "platform.support", PermissionLevel.operate, PermissionScope.company
    ),
    # Package 21: onboarding. Reading candidates is view at own reach (the service narrows
    # a manager to the candidates joining their team); changing one is HR's operate at
    # company reach. Verify/reject and task status are view: the company's settings decide
    # in the service whether the candidate's manager may act (box 3), and everyone else is
    # refused there.
    ("GET", "/api/v1/onboarding/config"): RouteRequirement(
        "hr.onboarding", PermissionLevel.view, PermissionScope.own
    ),
    ("GET", "/api/v1/onboarding/candidates"): RouteRequirement(
        "hr.onboarding", PermissionLevel.view, PermissionScope.own
    ),
    ("POST", "/api/v1/onboarding/candidates"): RouteRequirement(
        "hr.onboarding", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/onboarding/candidates/{candidate_id}"): RouteRequirement(
        "hr.onboarding", PermissionLevel.view, PermissionScope.own
    ),
    ("PATCH", "/api/v1/onboarding/candidates/{candidate_id}"): RouteRequirement(
        "hr.onboarding", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/candidates/{candidate_id}/withdraw"): RouteRequirement(
        "hr.onboarding", PermissionLevel.operate, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/candidates/{candidate_id}/convert"): RouteRequirement(
        "hr.onboarding", PermissionLevel.operate, PermissionScope.company
    ),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/verify",
    ): RouteRequirement("hr.onboarding", PermissionLevel.view, PermissionScope.own),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/reject",
    ): RouteRequirement("hr.onboarding", PermissionLevel.view, PermissionScope.own),
    (
        "POST",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/upload",
    ): RouteRequirement("hr.onboarding", PermissionLevel.operate, PermissionScope.company),
    (
        "GET",
        "/api/v1/onboarding/candidates/{candidate_id}/documents/{document_id}/file",
    ): RouteRequirement("hr.onboarding", PermissionLevel.view, PermissionScope.own),
    ("GET", "/api/v1/onboarding/tasks"): RouteRequirement(
        "hr.onboarding", PermissionLevel.view, PermissionScope.own
    ),
    ("PUT", "/api/v1/onboarding/tasks/{task_id}/status"): RouteRequirement(
        "hr.onboarding", PermissionLevel.view, PermissionScope.own
    ),
    # Inviting is its own key (Part G 2): HR and the owner by default, widened per company.
    ("POST", "/api/v1/onboarding/invites"): RouteRequirement(
        "hr.onboarding_invite", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/onboarding/invites"): RouteRequirement(
        "hr.onboarding_invite", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/invites/{invite_id}/cancel"): RouteRequirement(
        "hr.onboarding_invite", PermissionLevel.operate, PermissionScope.company
    ),
    ("GET", "/api/v1/onboarding/invite-templates"): RouteRequirement(
        "hr.onboarding_invite", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/invite-templates/preview"): RouteRequirement(
        "hr.onboarding_invite", PermissionLevel.view, PermissionScope.company
    ),
    # Writing templates and the checklist is configuration.
    ("POST", "/api/v1/onboarding/invite-templates"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/onboarding/invite-templates/{template_id}"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/invite-templates/{template_id}/default"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/onboarding/invite-templates/{template_id}"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("GET", "/api/v1/onboarding/task-templates"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.view, PermissionScope.company
    ),
    ("POST", "/api/v1/onboarding/task-templates"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("PUT", "/api/v1/onboarding/task-templates/{template_id}"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    ("DELETE", "/api/v1/onboarding/task-templates/{template_id}"): RouteRequirement(
        "hr.onboarding_setup", PermissionLevel.configure, PermissionScope.company
    ),
    # Package 23 (box 16): the caller's own quiet hours, read only.
    ("GET", "/api/v1/notifications/quiet-hours"): RouteRequirement(
        "platform.notifications", PermissionLevel.view, PermissionScope.own
    ),
}
