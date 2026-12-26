"""The permission catalogue: every key and what each company role gets by default.

Seeded by ``scripts/derive_permissions.py`` in package 1.2 from the guards that
shipped, so an untouched company behaves exactly as before. Maintained by hand
from package 1.3 on. A role missing from a key's mapping holds no access.
"""

from app.modules.identity.models import PermissionLevel, PermissionScope, UserRole

CatalogueEntry = tuple[str, dict[UserRole, tuple[PermissionLevel, PermissionScope]]]

CATALOGUE_DATA: dict[str, CatalogueEntry] = {
    "company.attendance_settings": (
        "Attendance settings",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "company.lifecycle": (
        "Deactivate the company",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "company.locations": (
        "Locations and branches",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "company.notice_period": (
        "Notice period defaults",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "company.permissions": (
        "Roles and permissions",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "company.profile": (
        "Company profile",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "company.workspaces": (
        "Create a workspace",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.clearance": (
        "Exit clearance queue and sign-off",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
        },
    ),
    "hr.groups": (
        "Groups: saved audiences used across the product",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.departments": (
        "Departments and their heads",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.employee_documents": (
        "Employee documents",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.employee_edit": (
        "View, edit or remove one employee",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.employee_export": (
        "Employee export",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
        },
    ),
    "hr.employees": (
        "The employee directory and employee lifecycle",
        {
            UserRole.owner: (
                PermissionLevel.configure,
                PermissionScope.company,
            ),  # package 25 (finding 17)
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    # Package 21 (O3, Part G 2): onboarding. A manager sees the candidates joining their
    # own team, read-only; only HR and the owner invite, and a company may widen that on
    # the Roles and permissions screen.
    "hr.onboarding": (
        "Onboarding: candidates, their documents and tasks",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
        },
    ),
    "hr.onboarding_invite": (
        "Invite, re-invite and schedule invites to candidates",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.onboarding_setup": (
        "Onboarding invite templates, task checklist and settings",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "hr.fnf": (
        "Full-and-final settlement",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.pan": (
        "Reveal a PAN",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.profile_changes": (
        "Ask for a profile change that needs approval",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.import_export": (
        "The bulk import and export screen",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.import_departments": (
        "Import departments",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.export_departments": (
        "Export departments",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.import_employees": (
        "Import employees",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "time_leave.import_holidays": (
        "Import holidays",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "time_leave.export_holidays": (
        "Export holidays",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.attrition_report": (
        "Attrition report by exit reason",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.clearance_checklist": (
        "The exit clearance checklist",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "hr.employee_fields": (
        "Employee fields: shown, mandatory, sections and custom fields",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.people_lists": (
        "Designations, grades and employment types",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "hr.letters": (
        "Ask for and download your own letters",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.letters_issue": (
        "Issue and reject letters",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.profile_sections": (
        "Profile sections: skills, education, experience and the rest",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.profile_verification": (
        "Verify education and experience",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.resignation_submit": (
        "Raise and withdraw a resignation",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "hr.resignations": (
        "Resignation list and approval",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
        },
    ),
    "identity.users": (
        "Administrators and role changes",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "payroll.bank_accounts": (
        "Payout bank accounts",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "payroll.payslips": (
        "Payslips",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.own),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "payroll.reimbursements": (
        "Reimbursement claims",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "payroll.runs": (
        "Payroll runs and their approval",
        {
            # configure = may TRY to unlock a finalized run (8.5, package 8b). Whether the
            # unlock succeeds is the company's unlock_window setting, not this grant.
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "payroll.dashboard": (
        "Payroll dashboard",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "payroll.adjustments": (
        "One-off pay: bonus, arrears and recoveries",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "payroll.documents": (
        "Payslip and letter templates",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "payroll.holds": (
        "Holding and releasing an employee's salary",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "payroll.statutory_overrides": (
        "PF, ESI, professional tax and tax regime for one employee",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "hr.asset_recovery": (
        "Override F&F asset deductions",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    # Package 6: HR or a department head may assign, decide a recovery or waive one only
    # when the owner grants it. Nobody but the owner holds these by default.
    "hr.asset_assign": (
        "Assign company assets and take them back",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "hr.asset_damage_recovery": (
        "Decide the recovery for a damaged asset",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "hr.asset_waive": (
        "Waive the recovery for a damaged asset",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "payroll.overtime": (
        "Overtime policies",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "payroll.raises": (
        "Raise proposals (phase 9): propose a raise, see proposals",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
        },
    ),
    "payroll.salary": (
        "Assigned salary and its history",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.own),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "payroll.statements": (
        "Tax worksheet, annual earnings and salary certificate",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.own),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "payroll.statutory_config": (
        "Statutory configuration",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "payroll.structures": (
        "Salary structures",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "performance.cycles": (
        "Appraisal cycles",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    # 9A F: building templates (the question bank) is a separate job from running a
    # cycle; one HR user may hold one and not the other.
    "performance.templates": (
        "Review templates and their questions",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    # 9A F: setting the multi-rater rules (which rater types exist) is its own grant.
    "performance.multirater": (
        "Multi-rater rules",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    # 9A F: publishing a cycle's results is its own job.
    "performance.publish": (
        "Publish appraisal results",
        {
            UserRole.owner: (
                PermissionLevel.configure,
                PermissionScope.company,
            ),  # package 25 (finding 17)
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    # Package 10: 9A named these three with the other four but did not add them; added
    # here with the same names (CC_PROMPT_10 Part F).
    "performance.assignment": (
        "Who is in a cycle and who reviews whom",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "performance.normalization": (
        "Normalize appraisal ratings",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "performance.hike": (
        "Appraisal salary hikes",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
        },
    ),
    "performance.goals": (
        "Goals",
        {
            UserRole.owner: (
                PermissionLevel.configure,
                PermissionScope.company,
            ),  # package 25 (finding 17)
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "performance.pips": (
        "Performance improvement plans",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "performance.reviews": (
        "Self and manager reviews",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "performance.summaries": (
        "Performance summaries",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "platform.notifications_config": (
        "Which notifications are sent, to whom, in app and by email",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "platform.templates": (
        "Message and letter templates",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    # Package 19 (S46, S51): raise support tickets and follow their thread. Where a ticket
    # goes is platform configuration, never a company permission (S48).
    "platform.support": (
        "Support tickets to the product's support team",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "platform.announcements": (
        "Announcements",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "platform.approval_inbox": (
        "Approvals waiting for me",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.approvals": (
        "Approvals: which forms need approval, and who approves",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "platform.audit_logs": (
        "Audit logs and their export",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "platform.dashboard": (
        "Dashboard",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.own),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "platform.files": (
        "File upload and signed links",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.jobs": (
        "Background job status",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.own),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "platform.notifications": (
        "Notifications",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.regions": (
        "Regions",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "platform.calendar": (
        "Own calendar notes, tasks and reminders",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.dashboard_layouts": (
        "Own dashboard arrangement",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.saved_views": (
        "Saved list views",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    # Package 20 (O33): choose the view everyone sees on a list before they make their own.
    "platform.company_views": (
        "Company default list views",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    # Package 20 (O31): download a list as it is on screen. Masked columns stay masked.
    "platform.list_export": (
        "Export a list view",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.own),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.own),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.own),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "platform.search": (
        "Global search",
        {
            UserRole.owner: (PermissionLevel.view, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.view, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "projects.documents": (
        "Project documents",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "projects.members": (
        "Project members and rates",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "projects.milestones": (
        "Milestones",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "projects.projects": (
        "Projects",
        {
            UserRole.owner: (
                PermissionLevel.configure,
                PermissionScope.company,
            ),  # package 25 (finding 17)
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "projects.task_comments": (
        "Task comments",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "projects.tasks": (
        "Tasks and board",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "projects.time_entries": (
        "Time entries",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "time_leave.attendance": (
        "Attendance and punches",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "time_leave.attendance_export": (
        "Attendance export",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
        },
    ),
    "time_leave.attendance_policies": (
        "Attendance policies and the monthly settlement",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "time_leave.work_calendars": (
        "Work calendars per location",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
        },
    ),
    "time_leave.holidays": (
        "Holidays",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "time_leave.leave_balances": (
        "Leave balances",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "time_leave.leave_types": (
        "Leave types",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
    "time_leave.leaves": (
        "Leave requests and approval",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "time_leave.regularization": (
        "Attendance regularization",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.operate, PermissionScope.team),
            UserRole.employee: (PermissionLevel.operate, PermissionScope.own),
        },
    ),
    "time_leave.shift_assignments": (
        "Shift assignments",
        {
            UserRole.owner: (PermissionLevel.operate, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.operate, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.team),
            UserRole.employee: (PermissionLevel.view, PermissionScope.own),
        },
    ),
    "time_leave.shifts": (
        "Shifts",
        {
            UserRole.owner: (PermissionLevel.configure, PermissionScope.company),
            UserRole.hr_admin: (PermissionLevel.configure, PermissionScope.company),
            UserRole.manager: (PermissionLevel.view, PermissionScope.company),
            UserRole.employee: (PermissionLevel.view, PermissionScope.company),
        },
    ),
}
