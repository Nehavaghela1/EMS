import type { CurrentUser } from "../../../app/auth-context";
import { canOpen as canOpenPath } from "../../../app/routeAccess";

/**
 * The Settings area's own menu (10.1), grouped by module. An item shows when the
 * signed-in person's live grant on `key` reaches `min` (the owner sees everything;
 * "My account" is for everyone). The server still checks every request.
 */

export type GrantLevel = "view" | "operate" | "configure";

export interface SettingsItem {
  label: string;
  to: string;
  key?: string;
  min?: GrantLevel;
  external?: boolean;
}

export interface SettingsGroup {
  title: string;
  items: SettingsItem[];
}

export const SETTINGS_NAV: SettingsGroup[] = [
  {
    title: "My account",
    items: [
      { label: "Profile and password", to: "/settings" },
      { label: "Sign-in security", to: "/settings/security" },
    ],
  },
  {
    title: "Company",
    items: [
      { label: "Profile and locale", to: "/settings/company", key: "company.profile", min: "operate" },
      { label: "Locations", to: "/settings/locations", key: "company.locations", min: "view" },
      { label: "Notice periods", to: "/settings/notice-periods", key: "company.notice_period", min: "configure" },
    ],
  },
  {
    title: "People and onboarding",
    items: [
      { label: "Employee codes", to: "/settings/employee-codes", key: "hr.employees", min: "operate" },
      { label: "Departments", to: "/settings/departments", key: "hr.departments", min: "configure" },
      { label: "Employee fields", to: "/settings/employee-fields", key: "hr.employee_fields", min: "configure" },
      { label: "Designations", to: "/settings/designations", key: "hr.people_lists", min: "configure" },
      { label: "Grades", to: "/settings/grades", key: "hr.people_lists", min: "configure" },
      { label: "Employment types", to: "/settings/employment-types", key: "hr.people_lists", min: "configure" },
      { label: "Profile changes", to: "/settings/profile-changes", key: "hr.employees", min: "operate" },
      { label: "Exit reasons", to: "/settings/exit-reasons", key: "hr.employees", min: "operate" },
      { label: "Exit clearance checklist", to: "/settings/clearance-checklist", key: "hr.clearance_checklist", min: "configure" },
    ],
  },
  {
    title: "Attendance",
    items: [
      { label: "Work week and hours", to: "/settings/attendance", key: "company.attendance_settings", min: "configure" },
      { label: "Policies and calendars", to: "/settings/policies", key: "time_leave.attendance_policies", min: "configure" },
      { label: "Shifts", to: "/settings/shifts", key: "time_leave.shifts", min: "configure" },
      { label: "Shift rotation and roster", to: "/settings/shift-roster", key: "time_leave.shifts", min: "configure" },
    ],
  },
  {
    title: "Leave",
    items: [
      { label: "Leave types", to: "/settings/leave-types", key: "time_leave.leave_types", min: "configure" },
      { label: "Leave year", to: "/settings/leave", key: "time_leave.leave_types", min: "configure" },
      { label: "Holidays", to: "/settings/holidays", key: "time_leave.holidays", min: "configure" },
      { label: "Optional holidays", to: "/settings/optional-holidays", key: "time_leave.holidays", min: "configure" },
    ],
  },
  {
    title: "Payroll",
    items: [
      { label: "Pay basis and raises", to: "/settings/payroll", key: "payroll.structures", min: "configure" },
      { label: "Run checks", to: "/settings/payroll-checks", key: "payroll.runs", min: "operate" },
      { label: "Structures and statutory", to: "/settings/payroll-setup", key: "payroll.structures", min: "configure" },
      { label: "Overtime", to: "/settings/overtime", key: "payroll.overtime", min: "configure" },
      { label: "Payslip and letter templates", to: "/settings/payroll-templates", key: "payroll.documents", min: "configure" },
      { label: "Employee payroll portal", to: "/settings/payroll-portal", key: "payroll.documents", min: "configure" },
    ],
  },
  {
    title: "Performance",
    items: [
      { label: "Cycles and question bank", to: "/settings/performance", key: "performance.cycles", min: "configure" },
    ],
  },
  {
    title: "Workplace",
    items: [
      { label: "Groups", to: "/settings/groups", key: "hr.groups", min: "view" },
      { label: "Approvals", to: "/settings/approvals", key: "platform.approvals", min: "configure" },
      { label: "Notifications", to: "/settings/notifications", key: "platform.notifications_config", min: "configure" },
      { label: "Templates", to: "/settings/templates", key: "platform.templates", min: "configure" },
      { label: "Import and export", to: "/settings/import-export", key: "platform.import_export", min: "view" },
      { label: "Audit log", to: "/settings/audit-log", key: "platform.audit_logs", min: "view" },
    ],
  },
  {
    title: "Security and access",
    items: [
      { label: "Company sign-in policy", to: "/settings/sign-in-policy", key: "company.permissions", min: "configure" },
      { label: "Roles and permissions", to: "/settings/permissions", key: "company.permissions", min: "view" },
    ],
  },
];

const RANK: Record<string, number> = { none: 0, view: 1, operate: 2, configure: 3 };

/** An item shows when the page behind it opens (routeAccess.ts) and, for a page that
 * is for changing settings, the person's grant reaches the level the item asks. */
export function canOpen(user: CurrentUser | null, item: SettingsItem): boolean {
  if (!canOpenPath(user, item.to)) return false;
  if (!item.key || !item.min) return true;
  if (!user) return false;
  if (user.role === "owner") return true;
  const grant = user.grants?.[item.key];
  return !!grant && RANK[grant.level] >= RANK[item.min];
}

/** The tab bar's shorter names for two long group titles (the titles themselves stay). */
export const TAB_LABELS: Record<string, string> = {
  "People and onboarding": "People",
  "Security and access": "Security",
};

export const tabLabel = (group: SettingsGroup): string => TAB_LABELS[group.title] ?? group.title;

/** An item whose page is outside the Settings area (it opens without the Settings menu):
 * marked `external` in SETTINGS_NAV, and any item whose address is not under /settings. */
export const isOutbound = (item: SettingsItem): boolean =>
  !!item.external || !item.to.startsWith("/settings");

/**
 * The menu group a route belongs to (pass `visibleNav(user)` as `groups` for only the
 * groups that person may open), so the active tab comes from the address (a
 * refresh or a deep link opens the right tab). The longest item address that is the
 * route itself or a parent of it wins, so /settings/locations/new is under Company.
 * An unknown /settings address falls back to My account.
 */
export function groupForPath(pathname: string, groups: SettingsGroup[] = SETTINGS_NAV): SettingsGroup | undefined {
  const normalized = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  const path = normalized === "/settings/department-rules" ? "/settings/departments" : normalized;
  let best: { group: SettingsGroup; length: number } | undefined;
  for (const group of groups) {
    for (const item of group.items) {
      if ((path === item.to || path.startsWith(`${item.to}/`)) && (!best || item.to.length > best.length)) {
        best = { group, length: item.to.length };
      }
    }
  }
  return best?.group;
}

/** The item a route opens (exact address, else its nearest parent item). */
export function itemForPath(pathname: string, group: SettingsGroup): SettingsItem | undefined {
  const normalized = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  const path = normalized === "/settings/department-rules" ? "/settings/departments" : normalized;
  return [...group.items]
    .sort((a, b) => b.to.length - a.to.length)
    .find((i) => path === i.to || path.startsWith(`${i.to}/`));
}

export function visibleNav(user: CurrentUser | null): SettingsGroup[] {
  return SETTINGS_NAV.map((g) => ({ ...g, items: g.items.filter((i) => canOpen(user, i)) })).filter(
    (g) => g.items.length > 0,
  );
}

