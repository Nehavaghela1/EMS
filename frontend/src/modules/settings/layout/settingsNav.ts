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
      { label: "Departments", to: "/departments", key: "hr.departments", min: "configure", external: true },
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
      { label: "Shifts", to: "/shifts", key: "time_leave.shifts", min: "configure", external: true },
    ],
  },
  {
    title: "Leave",
    items: [
      { label: "Leave types", to: "/settings/leave-types", key: "time_leave.leave_types", min: "configure" },
      { label: "Leave year", to: "/settings/leave", key: "time_leave.leave_types", min: "configure" },
      { label: "Holidays", to: "/holidays", key: "time_leave.holidays", min: "configure", external: true },
    ],
  },
  {
    title: "Payroll",
    items: [
      { label: "Pay basis and raises", to: "/settings/payroll", key: "payroll.structures", min: "configure" },
      { label: "Run checks", to: "/settings/payroll-checks", key: "payroll.runs", min: "operate" },
      { label: "Structures and statutory", to: "/payroll/setup", key: "payroll.structures", min: "configure", external: true },
      { label: "Overtime", to: "/settings/overtime", key: "payroll.overtime", min: "configure" },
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

export function visibleNav(user: CurrentUser | null): SettingsGroup[] {
  return SETTINGS_NAV.map((g) => ({ ...g, items: g.items.filter((i) => canOpen(user, i)) })).filter(
    (g) => g.items.length > 0,
  );
}

export function groupForPath(user: CurrentUser | null, pathname: string): SettingsGroup | undefined {
  return visibleNav(user).find((g) =>
    g.items.some((item) =>
      item.to === "/settings"
        ? pathname === "/settings"
        : pathname === item.to || pathname.startsWith(item.to + "/"),
    ),
  );
}
