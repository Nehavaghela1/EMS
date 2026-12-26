import type { CurrentUser, UserRole } from "./auth-context";
import { canGrant, type PermissionLevel, type PermissionScope } from "./useCan";

/**
 * Who may open each screen: one table, used by the route guard, the sidebar, the
 * search shortcuts and the Settings menu, so a link is shown exactly when the page
 * behind it opens.
 *
 * A screen is opened on a permission-matrix key: normally the requirement of the API
 * route the screen loads (tests/security/route_permissions.py), chosen so the default
 * matrix gives the same people as the role lists it replaces. The owner opens every
 * company screen. A screen with no catalogue key stays on roles, with the reason.
 * The server still checks every request.
 */
export type RouteRule =
  | { key: string; level: PermissionLevel; scope?: PermissionScope }
  | { roles: UserRole[]; reason: string };

const COMPANY_ROLES: UserRole[] = ["owner", "hr_admin", "manager", "employee"];
const PLATFORM = "Platform console: super admin only; the matrix covers company data only.";

export const ROUTE_ACCESS = {
  "/dashboard": { key: "platform.dashboard", level: "view" },
  "/admin": { roles: ["super_admin"], reason: PLATFORM },
  "/admin/statutory": { roles: ["super_admin"], reason: PLATFORM },
  // Package 25 phase 3: /platform/rate-sources and /platform/rate-drafts (super admin).
  "/admin/rate-changes": { roles: ["super_admin"], reason: PLATFORM },
  "/admin/payroll": { roles: ["super_admin"], reason: PLATFORM },
  "/admin/activity": { roles: ["super_admin"], reason: PLATFORM },
  "/admin/health": { roles: ["super_admin"], reason: PLATFORM },
  // Package 19 (S52): where tickets go and the desk. GET /platform/support/* (super admin).
  "/admin/support": { roles: ["super_admin"], reason: PLATFORM },
  // Package 19 (S46): GET /support/tickets (support_router.py).
  "/settings/support": { key: "platform.support", level: "view", scope: "company" },

  "/attendance": { key: "time_leave.attendance", level: "view" },
  // Package 22 (O42): GET /attendance/report: a manager the team, HR the company.
  "/attendance/report": { key: "time_leave.attendance", level: "view", scope: "team" },
  "/leaves": { key: "time_leave.leaves", level: "view" },
  "/shifts": { key: "time_leave.shifts", level: "view" },
  "/holidays": { key: "time_leave.holidays", level: "view" },

  "/employees": { key: "hr.employees", level: "view", scope: "team" },
  "/employees/new": { key: "hr.employees", level: "operate", scope: "company" },
  "/employees/:id/edit": { key: "hr.employee_edit", level: "operate", scope: "company" },
  "/employees/:id": { key: "hr.employees", level: "view", scope: "team" },
  // Package 21 (onboarding/router.py). GET /onboarding/candidates and /tasks are open to
  // a manager for their own team (the service scopes the rows); invites and templates
  // load GET /onboarding/invites and /invite-templates (hr.onboarding_invite, company).
  "/employees/onboarding": { key: "hr.onboarding", level: "view" },
  "/employees/onboarding/new": { key: "hr.onboarding", level: "operate", scope: "company" },
  "/employees/onboarding/:id": { key: "hr.onboarding", level: "view" },
  "/employees/onboarding/invites": { key: "hr.onboarding_invite", level: "view", scope: "company" },
  "/employees/onboarding/templates": { key: "hr.onboarding_invite", level: "view", scope: "company" },
  "/employees/onboarding/tasks": { key: "hr.onboarding", level: "view" },
  "/departments": { key: "hr.departments", level: "view" },
  "/org-chart": { key: "hr.employees", level: "view" },
  "/exits/clearance": { key: "hr.clearance", level: "view", scope: "team" },
  "/exits/resignations": { key: "hr.resignations", level: "view", scope: "team" },
  "/letters": { key: "hr.letters", level: "view" },
  "/letters/requests": { key: "hr.letters_issue", level: "view", scope: "company" },
  "/profile/changes": { key: "hr.profile_changes", level: "view" },

  "/payroll/setup": { key: "payroll.structures", level: "view", scope: "company" },
  "/payroll/dashboard": { key: "payroll.dashboard", level: "view", scope: "company" },
  "/payroll/run": { key: "payroll.runs", level: "view", scope: "company" },
  "/payroll/payslip": { key: "payroll.payslips", level: "view" },
  "/payroll/documents": { key: "payroll.statements", level: "view" },
  "/payroll/reimbursements": { key: "payroll.reimbursements", level: "view" },
  "/payroll/raises": { key: "payroll.raises", level: "view", scope: "team" },
  "/payroll/inputs": { key: "payroll.adjustments", level: "view", scope: "company" },
  "/payroll/fnf": { key: "hr.fnf", level: "view", scope: "company" },

  "/performance": { key: "performance.pips", level: "view", scope: "team" },
  "/performance/goals": { key: "performance.goals", level: "view" },
  "/performance/team-goals": { key: "performance.goals", level: "view", scope: "team" },
  "/performance/summaries": { key: "performance.summaries", level: "view", scope: "company" },
  "/performance/review/:employeeId": { key: "performance.reviews", level: "view", scope: "team" },
  "/performance/reviews": { key: "performance.reviews", level: "view", scope: "team" },
  // GET /performance/kras, /skills, /competencies, /nine-box (eval_methods_router.py).
  "/performance/eval-methods": { key: "performance.cycles", level: "view", scope: "company" },
  // GET /performance/templates (template_router.py).
  "/performance/templates": { key: "performance.templates", level: "configure", scope: "company" },
  // GET /performance/my-appraisal (template_router.py, own goals).
  "/performance/my-appraisal": { key: "performance.goals", level: "view", scope: "own" },
  // Package 10 (cycle_router.py).
  "/performance/appraisal-cycles": { key: "performance.cycles", level: "view", scope: "company" },
  "/performance/appraisal-cycles/:id": { key: "performance.cycles", level: "view", scope: "company" },
  "/performance/my-reviews": { key: "performance.reviews", level: "operate", scope: "own" },
  "/performance/form/:cycleId/:formType/:employeeId": { key: "performance.reviews", level: "operate", scope: "own" },
  "/performance/team": { key: "performance.reviews", level: "view", scope: "team" },

  "/projects": { key: "projects.projects", level: "view" },
  "/projects/:id": { key: "projects.projects", level: "view" },
  "/projects/:projectId/workspace": { key: "projects.projects", level: "view" },
  "/projects/time": { key: "projects.projects", level: "view" },
  "/projects/client-portal": { key: "projects.projects", level: "view" },
  "/timesheets": { key: "projects.time_entries", level: "view" },

  "/announcements": { key: "platform.announcements", level: "view" },
  "/announcements/new": { key: "platform.announcements", level: "operate", scope: "team" },
  "/approvals": { key: "platform.approval_inbox", level: "view" },
  // GET /chat/threads (chat/router.py).
  "/chat": { key: "hr.employees", level: "view", scope: "own" },
  // GET /assets (hr/asset_router.py).
  "/assets": { key: "hr.employees", level: "view", scope: "company" },
  // GET /assets/my, /assets/my/returns, /assets/heads (asset_router.py, package 6).
  "/assets/my": { key: "hr.employees", level: "view", scope: "own" },
  // GET /assets/returns/inbox: any employee may be a department head a return is handed to.
  "/assets/approvals": { key: "hr.employees", level: "view", scope: "own" },
  // GET /assets/categories.
  "/assets/categories": { key: "hr.employees", level: "view", scope: "company" },
  // GET /assets/damages.
  "/assets/damage": { key: "hr.asset_damage_recovery", level: "view", scope: "company" },
  // GET /assets (valuation per asset).
  "/assets/depreciation": { key: "hr.employees", level: "view", scope: "company" },

  "/settings": {
    roles: COMPANY_ROLES,
    reason: "The settings grid: each box is shown only when the server returns a setting the person may see.",
  },
  // The four settings surfaces (package 18, S39). Each key is the area the surface owns:
  // everyone holds platform.notifications (own), a manager holds hr.employees at team
  // reach, HR operates hr.employees company-wide, an admin operates company.profile.
  "/settings/my": { key: "platform.notifications", level: "operate", scope: "own" },
  "/settings/team": { key: "hr.employees", level: "view", scope: "team" },
  "/settings/hr": { key: "hr.employees", level: "operate", scope: "company" },
  "/settings/admin": { key: "company.profile", level: "operate", scope: "company" },
  "/settings/account": {
    roles: COMPANY_ROLES,
    reason: "The signed-in person's own profile and password; no feature key fits, everyone has it.",
  },
  "/settings/box/:boxId": {
    roles: COMPANY_ROLES,
    reason: "A settings box: the server returns only the settings this person may see (each has its own key).",
  },
  "/settings/box/:boxId/:pageId": {
    roles: COMPANY_ROLES,
    reason: "A page of a settings box: the server returns only the settings this person may see.",
  },
  "/settings/security": {
    roles: [...COMPANY_ROLES, "super_admin"],
    reason: "The signed-in person's own sign-in security; no feature key fits, everyone has it.",
  },
  "/settings/company": { key: "company.profile", level: "operate", scope: "company" },
  "/settings/locations": { key: "company.locations", level: "configure", scope: "company" },
  "/settings/locations/new": { key: "company.locations", level: "configure", scope: "company" },
  "/settings/locations/:id/edit": { key: "company.locations", level: "configure", scope: "company" },
  "/settings/notice-periods": { key: "company.notice_period", level: "configure", scope: "company" },
  "/settings/employee-codes": { key: "hr.employees", level: "operate", scope: "company" },
  "/settings/profile-changes": { key: "hr.employees", level: "operate", scope: "company" },
  "/settings/exit-reasons": { key: "hr.employees", level: "operate", scope: "company" },
  "/settings/clearance-checklist": { key: "hr.clearance_checklist", level: "view", scope: "company" },
  // The same pages as /departments, /shifts, /holidays and /payroll/setup, opened inside Settings.
  "/settings/departments": { key: "hr.departments", level: "view" },
  "/settings/department-rules": { key: "hr.departments", level: "configure", scope: "company" },
  "/settings/shifts": { key: "time_leave.shifts", level: "view" },
  "/settings/shift-roster": { key: "time_leave.shifts", level: "view" },
  "/settings/holidays": { key: "time_leave.holidays", level: "view" },
  "/settings/payroll-setup": { key: "payroll.structures", level: "view", scope: "company" },
  "/settings/employee-fields": { key: "hr.employee_fields", level: "view", scope: "company" },
  "/settings/performance": { key: "performance.cycles", level: "configure", scope: "company" },
  "/settings/designations": { key: "hr.people_lists", level: "view", scope: "company" },
  "/settings/grades": { key: "hr.people_lists", level: "view", scope: "company" },
  "/settings/employment-types": { key: "hr.people_lists", level: "view", scope: "company" },
  "/settings/attendance": { key: "company.attendance_settings", level: "configure", scope: "company" },
  "/settings/policies": { key: "time_leave.attendance_policies", level: "view", scope: "company" },
  "/settings/leave": { key: "time_leave.leave_types", level: "configure", scope: "company" },
  "/settings/optional-holidays": { key: "time_leave.holidays", level: "configure", scope: "company" },
  "/settings/leave-types": { key: "time_leave.leave_types", level: "configure", scope: "company" },
  "/settings/payroll": { key: "payroll.structures", level: "configure", scope: "company" },
  "/settings/payroll-checks": { key: "payroll.runs", level: "operate", scope: "company" },
  "/settings/overtime": { key: "payroll.overtime", level: "view", scope: "company" },
  "/settings/payroll-templates": { key: "payroll.documents", level: "view", scope: "company" },
  "/settings/payroll-portal": { key: "payroll.documents", level: "configure", scope: "company" },
  "/settings/groups": { key: "hr.groups", level: "view", scope: "company" },
  "/settings/approvals": { key: "platform.approvals", level: "view", scope: "company" },
  "/settings/notifications": { key: "platform.notifications_config", level: "view", scope: "company" },
  "/settings/templates": { key: "platform.templates", level: "view", scope: "company" },
  "/settings/import-export": { key: "platform.import_export", level: "view", scope: "company" },
  "/settings/audit-log": { key: "platform.audit_logs", level: "view", scope: "company" },
  "/settings/sign-in-policy": { key: "company.permissions", level: "view", scope: "company" },
  "/settings/permissions": { key: "company.permissions", level: "view", scope: "company" },
} satisfies Record<string, RouteRule>;

export type RoutePath = keyof typeof ROUTE_ACCESS;

/** Whether the signed-in person passes one rule. */
export function allows(user: CurrentUser | null, rule: RouteRule): boolean {
  if (!user) return false;
  if ("roles" in rule) return rule.roles.includes(user.role);
  return canGrant(user, rule.key, rule.level, rule.scope);
}

/** Whether a screen opens for this person. A path not in the table opens for anyone
 * signed in (the route guard is the only gate that needs the table to be whole). */
export function canOpen(user: CurrentUser | null, path: string): boolean {
  const rule = (ROUTE_ACCESS as Record<string, RouteRule>)[path];
  return rule ? allows(user, rule) : !!user;
}
