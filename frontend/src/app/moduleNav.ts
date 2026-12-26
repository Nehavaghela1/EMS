import type { CurrentUser } from "./auth-context";
import { canOpen } from "./routeAccess";
import { grantScope, type PermissionLevel, type PermissionScope } from "./useCan";

/**
 * Package UI-03 (Rule A3): every module splits into My Space, Team and Organization,
 * and each scope carries its OWN sub-navbar items. One table, shaped like
 * settingsNav.ts; one component (ScopeNav) draws it. Do not hand-write a navbar per
 * module.
 *
 * An item shows when two things hold:
 *  - the screen opens for the person (ROUTE_ACCESS, the same rule the route guard uses);
 *  - their grant on `need.key`, at `need.level`, reaches one of `need.scopes`.
 *
 * `scopes` is a list, not a minimum, on purpose. A screen the server scopes by the
 * caller's grant (the attendance list, the projects list) shows a manager their team
 * and HR the whole company: it is "Team attendance" to the first and "Company
 * attendance" to the second, and must never appear under both tabs for one person.
 *
 * A scope tab with no item for the person is not drawn (Rule A1): absent, not disabled.
 *
 * `to` may carry a query string (the Home tabs) and `:me`, replaced by the signed-in
 * person's employee id; an item with `:me` is dropped for someone with no employee
 * record.
 *
 * Items from the package table whose screen does not exist yet are left out on
 * purpose, listed in NOT_BUILT_YET below, so the gap is on record in the code.
 */

export type NavScope = "my" | "team" | "org";

/** Package 9A B1: the fallback only. Each module names its scopes by what is inside
 * them (`scopeLabels`); the keys and their permission meaning never change. */
export const SCOPE_LABELS: Record<NavScope, string> = {
  my: "My Space",
  team: "Team",
  org: "Organization",
};

/** The label a module shows for one scope: its own name, else the fallback. */
export function scopeLabel(mod: ModuleNav, scope: NavScope): string {
  return mod.scopeLabels?.[scope] ?? SCOPE_LABELS[scope];
}

export const SCOPE_ORDER: NavScope[] = ["my", "team", "org"];

export interface ScopeNeed {
  key: string;
  level: PermissionLevel;
  scopes: readonly PermissionScope[];
}

export interface ScopeNavItem {
  label: string;
  to: string;
  need: ScopeNeed;
}

export interface ModuleNav {
  id: string;
  label: string;
  /** Path prefixes that belong to this module. */
  paths: string[];
  /** 9A B1: what this module's scopes are called ("My Pay", "Team Pay", …). */
  scopeLabels?: Partial<Record<NavScope, string>>;
  items: Record<NavScope, ScopeNavItem[]>;
}

/** Any reach at all: the person's own record is always inside it. */
const ANY: readonly PermissionScope[] = ["own", "team", "department", "location", "company"];
/** Only the person's own record. */
const OWN: readonly PermissionScope[] = ["own"];
/** A manager's reach: their team or department, not the whole company. */
const TEAM: readonly PermissionScope[] = ["team", "department", "location"];
/** Team or wider: for actions (approvals) that are the same work at every reach. */
const TEAM_UP: readonly PermissionScope[] = ["team", "department", "location", "company"];
/** The whole organization. */
const ORG: readonly PermissionScope[] = ["company"];

const need = (key: string, level: PermissionLevel, scopes: readonly PermissionScope[]): ScopeNeed => ({
  key,
  level,
  scopes,
});

export const MODULE_NAV: ModuleNav[] = [
  {
    id: "home",
    label: "Home",
    paths: ["/dashboard", "/approvals", "/announcements"],
    scopeLabels: { my: "My Day", team: "My Team", org: "Company" },
    items: {
      my: [
        { label: "Overview", to: "/dashboard?space=my&tab=overview", need: need("platform.dashboard", "view", ANY) },
        { label: "Dashboard", to: "/dashboard?space=my&tab=dashboard", need: need("platform.dashboard", "view", ANY) },
        { label: "Calendar", to: "/dashboard?space=my&tab=calendar", need: need("platform.calendar", "view", ANY) },
      ],
      team: [
        { label: "Team overview", to: "/dashboard?space=team&tab=overview", need: need("time_leave.attendance", "view", TEAM) },
        { label: "Team calendar", to: "/dashboard?space=team&tab=calendar", need: need("time_leave.leaves", "view", TEAM) },
        { label: "Approvals", to: "/approvals", need: need("time_leave.leaves", "operate", TEAM_UP) },
      ],
      org: [
        { label: "Org dashboard", to: "/dashboard?space=org&tab=dashboard", need: need("platform.dashboard", "view", ORG) },
        { label: "Announcements", to: "/announcements", need: need("platform.announcements", "view", ORG) },
        { label: "Org calendar", to: "/dashboard?space=org&tab=calendar", need: need("time_leave.leaves", "view", ORG) },
      ],
    },
  },
  {
    id: "employees",
    label: "Employees",
    paths: ["/employees", "/exits/clearance", "/exits/resignations", "/profile/changes", "/letters"],
    scopeLabels: { my: "My Profile", team: "My Team", org: "People" },
    items: {
      my: [
        { label: "My profile", to: "/employees/:me", need: need("hr.employees", "view", ANY) },
        { label: "My documents", to: "/letters", need: need("hr.letters", "view", ANY) },
        { label: "My requests", to: "/profile/changes", need: need("hr.profile_changes", "view", ANY) },
      ],
      team: [
        { label: "My team", to: "/employees", need: need("hr.employees", "view", TEAM) },
        // Package 21 (O3): a manager sees the candidates joining their own team.
        { label: "Joining my team", to: "/employees/onboarding", need: need("hr.onboarding", "view", TEAM) },
        { label: "Resignations", to: "/exits/resignations", need: need("hr.resignations", "view", TEAM) },
      ],
      org: [
        { label: "Directory", to: "/employees", need: need("hr.employees", "view", ORG) },
        // Package 21 (O1, O2): one item; its four pages carry their own sub-navigation.
        { label: "Onboarding", to: "/employees/onboarding", need: need("hr.onboarding", "view", ORG) },
        { label: "Resignations", to: "/exits/resignations", need: need("hr.resignations", "view", ORG) },
        { label: "Offboarding", to: "/exits/clearance", need: need("hr.clearance", "view", ORG) },
        { label: "Groups", to: "/settings/groups", need: need("hr.groups", "view", ORG) },
      ],
    },
  },
  {
    id: "leave",
    label: "Leave",
    paths: ["/leaves", "/holidays"],
    scopeLabels: { my: "My Leave", team: "Team Leave", org: "Company Leave" },
    items: {
      my: [{ label: "My leave", to: "/leaves?employee_id=:me&employee_name=Me", need: need("time_leave.leaves", "view", ANY) }],
      team: [
        { label: "Team on leave", to: "/leaves?status=approved", need: need("time_leave.leaves", "view", TEAM) },
        { label: "Approvals", to: "/leaves?status=pending", need: need("time_leave.leaves", "operate", TEAM_UP) },
      ],
      org: [
        { label: "Leave summary", to: "/leaves", need: need("time_leave.leaves", "view", ORG) },
        // Managing holidays; everyone else sees them on the dashboard and calendar.
        { label: "Holidays", to: "/holidays", need: need("time_leave.holidays", "configure", ORG) },
      ],
    },
  },
  {
    id: "attendance",
    label: "Attendance",
    paths: ["/attendance", "/shifts"],
    scopeLabels: { my: "My Attendance", team: "Team Attendance", org: "Company Attendance" },
    items: {
      my: [
        { label: "My attendance", to: "/attendance?employee_id=:me&employee_name=Me", need: need("time_leave.attendance", "view", ANY) },
        { label: "My shift", to: "/shifts", need: need("time_leave.shift_assignments", "view", OWN) },
      ],
      team: [
        { label: "Team attendance", to: "/attendance", need: need("time_leave.attendance", "view", TEAM) },
        { label: "Team attendance report", to: "/attendance/report", need: need("time_leave.attendance", "view", TEAM) },
        { label: "Team shifts", to: "/shifts", need: need("time_leave.shift_assignments", "view", TEAM) },
        { label: "Team roster", to: "/settings/shift-roster", need: need("time_leave.shift_assignments", "view", TEAM) },
      ],
      org: [
        { label: "Company attendance", to: "/attendance", need: need("time_leave.attendance", "view", ORG) },
        { label: "Attendance report", to: "/attendance/report", need: need("time_leave.attendance", "view", ORG) },
        { label: "Shifts", to: "/shifts", need: need("time_leave.shifts", "configure", ORG) },
      ],
    },
  },
  {
    id: "payroll",
    label: "Payroll",
    paths: ["/payroll"],
    scopeLabels: { my: "My Pay", team: "Team Pay", org: "Company Payroll" },
    items: {
      my: [
        { label: "My payslips", to: "/payroll/payslip", need: need("payroll.payslips", "view", ANY) },
        // A manager reviews direct reports' claims on this same screen (by role, server-side).
        { label: "My reimbursements", to: "/payroll/reimbursements", need: need("payroll.reimbursements", "view", OWN) },
        { label: "My statements", to: "/payroll/documents", need: need("payroll.statements", "view", OWN) },
      ],
      team: [{ label: "Team raises", to: "/payroll/raises", need: need("payroll.raises", "view", TEAM) }],
      org: [
        { label: "Salary Structures", to: "/payroll/setup", need: need("payroll.structures", "view", ORG) },
        { label: "Pay Run", to: "/payroll/run", need: need("payroll.runs", "view", ORG) },
        { label: "Payroll Dashboard", to: "/payroll/dashboard", need: need("payroll.dashboard", "view", ORG) },
        { label: "Payroll Inputs", to: "/payroll/inputs", need: need("payroll.adjustments", "view", ORG) },
        { label: "Pay Statements", to: "/payroll/documents", need: need("payroll.statements", "view", ORG) },
        { label: "Salary Raises", to: "/payroll/raises", need: need("payroll.raises", "view", ORG) },
        { label: "Reimbursement Claims", to: "/payroll/reimbursements", need: need("payroll.reimbursements", "view", ORG) },
        { label: "Full & Final Settlements", to: "/payroll/fnf", need: need("hr.fnf", "view", ORG) },
      ],
    },
  },
  {
    id: "performance",
    label: "Performance",
    paths: ["/performance"],
    scopeLabels: { my: "My Performance", team: "My Team's Reviews", org: "Company Performance" },
    items: {
      my: [
        { label: "My goals", to: "/performance/goals", need: need("performance.goals", "view", ANY) },
        { label: "My reviews to write", to: "/performance/my-reviews", need: need("performance.reviews", "operate", ANY) },
      ],
      team: [
        { label: "Team performance", to: "/performance/team", need: need("performance.reviews", "view", TEAM) },
        { label: "Team goals", to: "/performance/team-goals", need: need("performance.goals", "view", TEAM) },
        { label: "Reviews waiting", to: "/performance/reviews", need: need("performance.reviews", "view", TEAM) },
        { label: "Improvement plans", to: "/performance", need: need("performance.pips", "view", TEAM) },
      ],
      org: [
        { label: "Improvement plans & separations", to: "/performance", need: need("performance.cycles", "configure", ORG) },
        { label: "Run cycles", to: "/performance/appraisal-cycles", need: need("performance.cycles", "view", ORG) },
        { label: "Performance Summaries", to: "/performance/summaries", need: need("performance.summaries", "view", ORG) },
        { label: "All goals", to: "/performance/team-goals", need: need("performance.goals", "view", ORG) },
        { label: "All Reviews", to: "/performance/reviews", need: need("performance.reviews", "view", ORG) },
      ],
    },
  },
  {
    id: "timesheet",
    label: "Timesheet",
    paths: ["/timesheets"],
    scopeLabels: { my: "My Timesheet", team: "Team Timesheets", org: "Company Timesheets" },
    items: {
      my: [{ label: "My timesheet", to: "/timesheets", need: need("projects.time_entries", "view", ANY) }],
      team: [{ label: "Timesheet Approvals", to: "/timesheets?tab=approval", need: need("projects.time_entries", "operate", TEAM_UP) }],
      org: [],
    },
  },
  {
    id: "assets",
    label: "Assets",
    paths: ["/assets"],
    scopeLabels: { my: "My Assets", team: "Asset Requests", org: "Company Assets" },
    items: {
      // "Request an asset", "Team assets" and an org "Assignments" list have no backend
      // yet (BLOCKERS B4): under Rule 14 they are not drawn.
      my: [{ label: "My assets", to: "/assets/my", need: need("hr.employees", "view", OWN) }],
      team: [{ label: "Asset Approvals", to: "/assets/approvals", need: need("hr.employees", "view", OWN) }],
      org: [
        { label: "Asset Register", to: "/assets", need: need("hr.employees", "view", ORG) },
        { label: "Asset Categories", to: "/assets/categories", need: need("hr.employees", "view", ORG) },
        { label: "Damage Recovery", to: "/assets/damage", need: need("hr.asset_damage_recovery", "view", ORG) },
        { label: "Asset Depreciation", to: "/assets/depreciation", need: need("hr.employees", "view", ORG) },
      ],
    },
  },
  {
    id: "projects",
    label: "Projects",
    paths: ["/projects"],
    scopeLabels: { my: "My Work", team: "Team Projects", org: "All Projects" },
    items: {
      my: [{ label: "My projects", to: "/projects", need: need("projects.projects", "view", OWN) }],
      team: [{ label: "Team projects", to: "/projects", need: need("projects.projects", "view", TEAM) }],
      org: [{ label: "All projects", to: "/projects", need: need("projects.projects", "view", ORG) }],
    },
  },
];

/** Items from the package table with no screen yet, by module and scope. */
export const NOT_BUILT_YET: Record<string, Partial<Record<NavScope, string[]>>> = {
  home: { team: ["Department dashboard"] },
  employees: {
    team: ["Team documents", "Probation due"],
    org: ["Insights", "HR Process", "Delegation"],
  },
  leave: { my: ["Apply", "My balance", "My requests"], team: ["Team balances"], org: ["Leave reports"] },
  attendance: { my: ["Regularize"], team: ["Approvals"], org: ["Rotation", "Penalties"] },
  payroll: { my: ["My tax declarations"], team: ["Team reimbursements"], org: [] },
  performance: {
    my: ["My appraisal", "My feedback"],
    team: ["My ratings to give", "Team summary"],
    org: ["Appraisal cycle", "PIP", "Separation"],
  },
  timesheet: { my: ["My jobs", "Submit"], team: ["Team timesheets", "Utilization"], org: ["All timesheets", "Billable split", "Payroll export"] },
  assets: {
    my: ["My assets", "Request an asset", "Return"],
    team: ["Team assets", "Assign", "Approvals"],
    org: ["Categories", "Assignments", "Damage", "Depreciation"],
  },
  projects: { my: ["My tasks", "My time"], team: ["Team allocation"], org: ["Clients", "Billing", "Reports"] },
};

export interface ResolvedItem extends ScopeNavItem {
  scope: NavScope;
  /** `to` with `:me` filled in. */
  href: string;
}

/** The ROUTE_ACCESS address behind an item: no query, `:me` as the `:id` pattern. */
function routeOf(to: string): string {
  return to.split("?")[0].replace(":me", ":id");
}

function reaches(user: CurrentUser | null, n: ScopeNeed): boolean {
  const scope = grantScope(user, n.key, n.level);
  return scope !== null && n.scopes.includes(scope);
}

/** The items of one module the person may see, per scope, with `:me` resolved. */
export function visibleScopeItems(user: CurrentUser | null, mod: ModuleNav): Record<NavScope, ResolvedItem[]> {
  const me = user?.employee?.id ?? null;
  const out: Record<NavScope, ResolvedItem[]> = { my: [], team: [], org: [] };
  for (const scope of SCOPE_ORDER) {
    for (const item of mod.items[scope]) {
      if (item.to.includes(":me") && !me) continue;
      if (!reaches(user, item.need)) continue;
      if (!canOpen(user, routeOf(item.to))) continue;
      out[scope].push({ ...item, scope, href: me ? item.to.split(":me").join(me) : item.to });
    }
  }
  return out;
}

const LAST_KEY = (modId: string) => `ems.nav.last.${modId}`;

/** 9A C3: remember, for this browser session, the last address seen in a module. */
export function rememberModuleAddress(modId: string, address: string): void {
  try {
    window.sessionStorage.setItem(LAST_KEY(modId), address);
  } catch {
    // Storage refused (private mode): returning lands on the first item instead.
  }
}

/**
 * 9A C1 + C3: where opening a module lands. The address last seen in it this session
 * when the person can still open it, else the first visible scope's first visible item.
 * Null when nothing in the module is visible to the person.
 */
export function moduleEntry(user: CurrentUser | null, mod: ModuleNav): string | null {
  const items = visibleScopeItems(user, mod);
  const all = SCOPE_ORDER.flatMap((s) => items[s]);
  if (all.length === 0) return null;
  let last: string | null = null;
  try {
    last = window.sessionStorage.getItem(LAST_KEY(mod.id));
  } catch {
    last = null;
  }
  if (last && canOpen(user, routeOf(last)) && moduleForPath(last.split("?")[0])?.id === mod.id) {
    return last;
  }
  return all[0].href;
}

/** The module whose paths contain `pathname` (the longest prefix wins). */
export function moduleForPath(pathname: string): ModuleNav | undefined {
  let best: ModuleNav | undefined;
  let bestLen = -1;
  for (const mod of MODULE_NAV) {
    for (const p of mod.paths) {
      if ((pathname === p || pathname.startsWith(`${p}/`)) && p.length > bestLen) {
        best = mod;
        bestLen = p.length;
      }
    }
  }
  return best;
}

/** Whether ScopeNav draws anything for this address and person. The shell's older
 * per-module strip is drawn only where this is false. */
export function hasScopeNav(user: CurrentUser | null, pathname: string): boolean {
  const mod = moduleForPath(pathname);
  if (!mod) return false;
  const items = visibleScopeItems(user, mod);
  return SCOPE_ORDER.some((s) => items[s].length > 0);
}

/** The item the current address is showing: same path, and every query value the item
 * names present in the address. The item naming the most values wins, so
 * "/leaves?status=pending" beats "/leaves". */
export function activeItem(items: ResolvedItem[], pathname: string, search: string): ResolvedItem | undefined {
  const here = new URLSearchParams(search);
  let best: ResolvedItem | undefined;
  let bestCount = -1;
  for (const item of items) {
    const [path, query = ""] = item.href.split("?");
    if (path !== pathname) continue;
    const wanted = new URLSearchParams(query);
    let ok = true;
    let count = 0;
    wanted.forEach((value, name) => {
      count += 1;
      if (here.get(name) !== value) ok = false;
    });
    if (ok && count > bestCount) {
      best = item;
      bestCount = count;
    }
  }
  return best;
}
