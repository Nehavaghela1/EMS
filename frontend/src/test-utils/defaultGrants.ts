/**
 * GENERATED from app/core/permission_catalogue.py (CATALOGUE_DATA role defaults); kept in
 * step by tests/unit/test_frontend_default_grants.py. Test data only: what a real
 * /auth/me returns as `grants` for each role under the default matrix, so page tests
 * sign in a realistic user. Never import from app code.
 */
import type { CurrentUser, UserRole } from "../app/auth-context";

type Grants = NonNullable<CurrentUser["grants"]>;

export const DEFAULT_GRANTS: Record<string, Grants> = {
  "employee": {
    "company.locations": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "company.profile": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.departments": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_documents": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.employee_edit": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.employee_fields": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.employees": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "hr.letters": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.pan": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.people_lists": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_changes": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.profile_sections": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.resignation_submit": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "payroll.bank_accounts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "payroll.payslips": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "payroll.reimbursements": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "payroll.salary": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "payroll.statements": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "performance.cycles": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "performance.goals": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "performance.pips": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "performance.reviews": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "performance.summaries": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "platform.announcements": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.approval_inbox": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.calendar": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "platform.dashboard_layouts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.files": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.jobs": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "platform.list_export": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.notifications": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.regions": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.saved_views": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.search": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "projects.documents": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "projects.members": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "projects.milestones": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "projects.projects": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "projects.task_comments": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "projects.tasks": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "projects.time_entries": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.attendance": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.holidays": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_balances": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.leave_types": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leaves": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.regularization": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.shift_assignments": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "time_leave.shifts": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    }
  },
  "hr_admin": {
    "company.attendance_settings": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.locations": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.notice_period": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.permissions": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "company.profile": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "company.workspaces": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.attrition_report": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.clearance": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.clearance_checklist": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.departments": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_documents": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_edit": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_fields": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.employees": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.export_departments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.fnf": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.groups": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.import_departments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.import_employees": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.letters": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.letters_issue": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding_invite": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding_setup": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.pan": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.people_lists": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_changes": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.profile_sections": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_verification": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.resignation_submit": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.resignations": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "identity.users": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.adjustments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.bank_accounts": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.documents": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.holds": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.overtime": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.payslips": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.raises": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.reimbursements": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.runs": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.salary": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statements": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statutory_config": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statutory_overrides": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.structures": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.assignment": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.cycles": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.goals": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.hike": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.multirater": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.normalization": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.pips": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.publish": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.reviews": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.summaries": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.templates": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.announcements": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.approval_inbox": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.approvals": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.audit_logs": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.calendar": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.company_views": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.dashboard_layouts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.files": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.import_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.jobs": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.list_export": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.notifications": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.notifications_config": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.regions": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.saved_views": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.search": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.support": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.templates": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "projects.documents": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.members": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.milestones": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.projects": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.task_comments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.tasks": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.time_entries": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance_policies": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.export_holidays": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.holidays": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.import_holidays": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_balances": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_types": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leaves": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.regularization": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.shift_assignments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.shifts": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.work_calendars": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    }
  },
  "manager": {
    "company.locations": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "company.profile": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.clearance": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "hr.departments": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_documents": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.employee_edit": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.employee_export": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "hr.employee_fields": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.employees": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "hr.groups": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.letters": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.onboarding": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "hr.pan": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.people_lists": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_changes": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.profile_sections": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.resignation_submit": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.resignations": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "payroll.bank_accounts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "payroll.payslips": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "payroll.raises": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "payroll.reimbursements": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "payroll.salary": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "payroll.statements": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "performance.cycles": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "performance.goals": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "performance.hike": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "performance.pips": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "performance.reviews": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "performance.summaries": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "platform.announcements": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.approval_inbox": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.calendar": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "platform.dashboard_layouts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.files": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.jobs": {
      "level": "view",
      "mode": "default",
      "scope": "own"
    },
    "platform.list_export": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.notifications": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.regions": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.saved_views": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.search": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "projects.documents": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.members": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.milestones": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.projects": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.task_comments": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.tasks": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "projects.time_entries": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.attendance": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.holidays": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_balances": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.leave_types": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leaves": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.regularization": {
      "level": "operate",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.shift_assignments": {
      "level": "view",
      "mode": "default",
      "scope": "team"
    },
    "time_leave.shifts": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    }
  },
  "owner": {
    "company.attendance_settings": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.lifecycle": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "company.locations": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.notice_period": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.permissions": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "company.profile": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "company.workspaces": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.asset_assign": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.asset_damage_recovery": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.asset_recovery": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.asset_waive": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.attrition_report": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.clearance": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.clearance_checklist": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.departments": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_documents": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_edit": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.employee_fields": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.employees": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.export_departments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.fnf": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "hr.groups": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.import_departments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.import_employees": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.letters": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.letters_issue": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding_invite": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.onboarding_setup": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.pan": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.people_lists": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_changes": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "hr.profile_sections": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.profile_verification": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.resignation_submit": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "hr.resignations": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "identity.users": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.adjustments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.bank_accounts": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.documents": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.holds": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.overtime": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.payslips": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.raises": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.reimbursements": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.runs": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.salary": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statements": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statutory_config": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "payroll.statutory_overrides": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "payroll.structures": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.assignment": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.cycles": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.goals": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.hike": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.multirater": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.normalization": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.pips": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.publish": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "performance.reviews": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.summaries": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "performance.templates": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.announcements": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.approval_inbox": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.approvals": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.audit_logs": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.calendar": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.company_views": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.dashboard": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.dashboard_layouts": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.files": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.import_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.jobs": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.list_export": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.notifications": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.notifications_config": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "platform.regions": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.saved_views": {
      "level": "operate",
      "mode": "default",
      "scope": "own"
    },
    "platform.search": {
      "level": "view",
      "mode": "default",
      "scope": "company"
    },
    "platform.support": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "platform.templates": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "projects.documents": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.members": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.milestones": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.projects": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "projects.task_comments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.tasks": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "projects.time_entries": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance_export": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.attendance_policies": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.export_holidays": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.holidays": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.import_holidays": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_balances": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leave_types": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.leaves": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.regularization": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.shift_assignments": {
      "level": "operate",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.shifts": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    },
    "time_leave.work_calendars": {
      "level": "configure",
      "mode": "default",
      "scope": "company"
    }
  }
};

/** The grants /auth/me sends for `role` under the default matrix ({} for super admin and owner-less roles). */
export function defaultGrants(role: UserRole | string): Grants {
  return { ...DEFAULT_GRANTS[role] };
}
