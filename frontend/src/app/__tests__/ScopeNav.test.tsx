import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import type { CurrentUser, UserRole } from "../auth-context";
import { ScopeNav } from "../ScopeNav";
import { MODULE_NAV, visibleScopeItems } from "../moduleNav";
import { DEFAULT_GRANTS } from "../../test-utils/defaultGrants";

/**
 * Package UI-03 §7 tests 1 to 4: the scope tabs and the per-scope sub-navbar.
 * The bug being fixed: Home showed the same items under Team as under My Space.
 */

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({ user: mockUser, status: "authenticated" }),
}));

type Grants = NonNullable<CurrentUser["grants"]>;

function person(role: UserRole, grants: Grants): CurrentUser {
  return {
    id: `usr-${role}`,
    email: `${role}@example.com`,
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-me", first_name: "Pat", last_name: "Person" },
    permissions: [],
    grants,
  } as unknown as CurrentUser;
}

/** The role's default grants with every reach replaced. */
function withScope(role: string, scope: string): Grants {
  const out: Grants = {};
  for (const [key, g] of Object.entries(DEFAULT_GRANTS[role])) out[key] = { ...g, scope };
  return out;
}

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route
          path="*"
          element={
            <>
              <ScopeNav />
              <Where />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

const tabNames = () => screen.queryAllByRole("tab").map((t) => t.textContent);
const itemNames = () =>
  within(screen.getByRole("list", { name: /items$/ }))
    .getAllByRole("link")
    .map((a) => a.textContent);

describe("ScopeNav", () => {
  beforeEach(() => {
    mockUser = null;
  });

  it("1. a user whose grants reach only their own record sees only their own scope", () => {
    mockUser = person("employee", withScope("employee", "own"));
    renderAt("/dashboard");
    expect(tabNames()).toEqual(["My Day"]);
    expect(screen.queryByRole("tab", { name: "My Team" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "Company" })).toBeNull();
  });

  it("2. a user whose grants reach their team sees their own and team scopes, not company", () => {
    mockUser = person("manager", withScope("manager", "team"));
    renderAt("/dashboard");
    expect(tabNames()).toEqual(["My Day", "My Team"]);
    expect(screen.queryByRole("tab", { name: "Company" })).toBeNull();
  });

  it("9A B1: scope tabs name what is inside them, per module", () => {
    mockUser = person("hr_admin", DEFAULT_GRANTS.hr_admin);
    renderAt("/payroll/run");
    expect(tabNames()).toEqual(["My Pay", "Company Payroll"]);
    expect(screen.getByRole("link", { name: "Salary Structures" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Payroll Inputs" })).toBeInTheDocument();
  });

  it("3. Team carries its own items, not My Space's: switching tabs changes the sub-navbar", async () => {
    mockUser = person("manager", DEFAULT_GRANTS.manager);
    renderAt("/dashboard");
    const mine = itemNames();
    expect(mine).toEqual(["Overview", "Dashboard", "Calendar"]);

    await userEvent.click(screen.getByRole("tab", { name: "My Team" }));
    expect(screen.getByTestId("where").textContent).toBe("/dashboard?space=team&tab=overview");
    const team = itemNames();
    expect(team).toContain("Team overview");
    expect(team).toContain("Team calendar");
    expect(team.filter((label) => mine.includes(label))).toEqual([]);
    expect(screen.getByRole("tab", { name: "My Team" })).toHaveAttribute("aria-selected", "true");
  });

  it("3. for every module and every default role, no address appears under two scopes", () => {
    for (const role of ["owner", "hr_admin", "manager", "employee"] as const) {
      const user = person(role, DEFAULT_GRANTS[role]);
      for (const mod of MODULE_NAV) {
        const items = visibleScopeItems(user, mod);
        const my = items.my.map((i) => i.href);
        const team = items.team.map((i) => i.href);
        const org = items.org.map((i) => i.href);
        expect(team.filter((h) => my.includes(h)), `${role} ${mod.id} team vs my`).toEqual([]);
        expect(team.filter((h) => org.includes(h)), `${role} ${mod.id} team vs org`).toEqual([]);
        expect(my.filter((h) => org.includes(h)), `${role} ${mod.id} my vs org`).toEqual([]);
      }
    }
  });

  it("4. an item whose screen the user cannot open is absent", () => {
    // The grant reaches the team for both attendance and shift assignments, but the
    // shift screens (/shifts, /settings/shift-roster) open on time_leave.shifts, which
    // this person does not hold.
    mockUser = person("manager", {
      "time_leave.attendance": { level: "view", scope: "team", mode: "default" },
      "time_leave.shift_assignments": { level: "view", scope: "team", mode: "default" },
    } as Grants);
    renderAt("/attendance");
    expect(tabNames()).toEqual(["My Attendance", "Team Attendance"]);
    expect(screen.getByRole("tab", { name: "Team Attendance" })).toHaveAttribute("aria-selected", "true");
    // "Team shifts" and "Team roster" pass the grant check but not the screen's rule.
    expect(itemNames()).toEqual(["Team attendance", "Team attendance report"]);
    expect(screen.queryByRole("link", { name: "Team roster" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Team shifts" })).toBeNull();
  });

  it("marks the page on screen as current, with the most specific address winning", () => {
    mockUser = person("manager", DEFAULT_GRANTS.manager);
    renderAt("/leaves?status=pending");
    expect(screen.getByRole("tab", { name: "Team Leave" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("link", { name: "Approvals" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Team on leave" })).not.toHaveAttribute("aria-current");
  });

  it("fills :me with the person's employee id and draws nothing outside every module", () => {
    mockUser = person("employee", DEFAULT_GRANTS.employee);
    const { unmount } = renderAt("/leaves");
    expect(screen.getByRole("link", { name: "My leave" })).toHaveAttribute(
      "href",
      "/leaves?employee_id=emp-me&employee_name=Me",
    );
    unmount();
    renderAt("/settings/company");
    expect(screen.queryByRole("navigation")).toBeNull();
  });
});
