import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SETTINGS_NAV, groupForPath, isOutbound, visibleNav } from "../layout/settingsNav";
import { SettingsLayout } from "../layout/SettingsLayout";
import { AppLayout } from "../../../app/AppLayout";
import type { CurrentUser } from "../../../app/auth-context";

let mockUser: CurrentUser | null = null;

vi.mock("../../../app/auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    logout: vi.fn(),
    establishSession: vi.fn(),
  }),
}));

vi.mock("../../../app/timer-context", () => ({
  useTimer: () => ({
    activeTimer: null,
    elapsedSeconds: 0,
    formatTime: () => "00:00:00",
    stopTimer: vi.fn(),
  }),
}));

vi.mock("../../identity/api", () => ({
  getUserWorkspaces: vi.fn().mockResolvedValue({ data: { workspaces: [] } }),
  switchWorkspace: vi.fn(),
  getMyCompany: vi.fn().mockResolvedValue({ data: { name: "Acme", logo_url: null } }),
}));

vi.mock("../../platform/api", () => ({
  fetchDashboard: vi.fn().mockResolvedValue({ data: {} }),
  globalSearch: vi.fn().mockResolvedValue({ data: { results: [] } }),
  // The shell's ReminderWatcher (package UI-03) reads pending calendar reminders.
  listPendingReminders: vi.fn().mockResolvedValue([]),
  // Package 23: and whether the person is inside their quiet hours.
  getQuietHours: vi.fn().mockResolvedValue({ enabled: false, active: false }),
}));

vi.mock("../../../shared/components/NotificationBell", () => ({
  NotificationBell: () => null,
}));

vi.mock("../../../shared/components/CompanyLogo", () => ({
  CompanyLogo: () => null,
}));

function makeOwner(): CurrentUser {
  return {
    id: 1,
    email: "owner@example.com",
    role: "owner",
    grants: {},
  } as unknown as CurrentUser;
}

function makeEmployee(grants: Record<string, { level: "view" | "operate" | "configure"; scope: string }> = {}): CurrentUser {
  return {
    id: 2,
    email: "emp@example.com",
    role: "employee",
    grants,
  } as unknown as CurrentUser;
}

function renderWithRouter(ui: React.ReactElement, initialEntry: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("groupForPath", () => {
  it("returns the correct group for every item route in SETTINGS_NAV", () => {
    const owner = makeOwner();
    for (const group of SETTINGS_NAV) {
      for (const item of group.items) {
        const found = groupForPath(item.to, visibleNav(owner));
        expect(found?.title).toBe(group.title);
      }
    }
  });

  it("returns undefined for a non-settings path", () => {
    const owner = makeOwner();
    expect(groupForPath("/dashboard", visibleNav(owner))).toBeUndefined();
    expect(groupForPath("/employees", visibleNav(owner))).toBeUndefined();
    expect(groupForPath("/payroll/run", visibleNav(owner))).toBeUndefined();
  });
});

describe("Settings navigation sidebar and tabs", () => {
  beforeEach(() => {
    mockUser = makeOwner();
  });

  it("deep link to /settings/overtime opens Payroll in sidebar and marks Overtime as active tab", () => {
    renderWithRouter(
      <AppLayout>
        <SettingsLayout>
          <div>Overtime Content</div>
        </SettingsLayout>
      </AppLayout>,
      "/settings/overtime",
    );

    const payrollLinks = screen.getAllByRole("link", { name: "Payroll" });
    expect(payrollLinks.length).toBeGreaterThan(0);

    // 10.1c: Payroll is the selected tab; Overtime is the current page link below it.
    expect(screen.getByRole("tab", { name: "Payroll" })).toHaveAttribute("aria-selected", "true");
    const overtimeLink = screen.getByRole("link", { name: "Overtime" });
    expect(overtimeLink).toHaveAttribute("aria-current", "page");
  });

  it("hides a group whose items are all permission-hidden from both sidebar and tab row", () => {
    mockUser = makeEmployee({});
    expect(visibleNav(mockUser).map((g) => g.title)).toEqual(["My account"]);

    renderWithRouter(
      <AppLayout>
        <SettingsLayout>
          <div>Company Content</div>
        </SettingsLayout>
      </AppLayout>,
      "/settings/company",
    );

    expect(screen.queryByRole("link", { name: "Company" })).toBeNull();
    // 10.1c: the tab row holds only the one group this person may open.
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["My account"]);
  });

  it("a user without payroll permission sees no Payroll group", () => {
    mockUser = makeEmployee({
      "company.profile": { level: "operate", scope: "company" },
      "company.locations": { level: "view", scope: "company" },
    });

    renderWithRouter(
      <AppLayout>
        <SettingsLayout>
          <div>Company Content</div>
        </SettingsLayout>
      </AppLayout>,
      "/settings/company",
    );

    expect(screen.getByRole("link", { name: "Profile and locale" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Payroll" })).toBeNull();
  });

  it("renders the external arrow glyph only on the external items", () => {
    const owner = makeOwner();
    // Work prompt 23 added Shifts (Attendance) as a link to its existing screen.
    const externalPaths = ["/departments", "/holidays", "/payroll/setup", "/shifts"];

    for (const group of SETTINGS_NAV) {
      const { unmount } = renderWithRouter(
        <SettingsLayout>
          <div>Content</div>
        </SettingsLayout>,
        group.items[0].to,
      );

      // 10.1c: a group's pages are links on the second row; one-page groups have none.
      for (const item of group.items.length > 1 ? group.items : []) {
        const tab = screen.getByRole("link", {
          name: externalPaths.includes(item.to)
            ? `${item.label}, opens outside Settings`
            : item.label,
        });
        if (externalPaths.includes(item.to)) {
          expect(tab.textContent).toContain("↗");
        } else {
          expect(tab.textContent).not.toContain("↗");
        }
      }
      unmount();
    }
    expect(owner.role).toBe("owner");
  });
});

describe("merge with 10.1c: one rule for pages outside Settings", () => {
  it("every item flagged external lives outside /settings, and every item outside it is flagged", () => {
    for (const group of SETTINGS_NAV) {
      for (const item of group.items) {
        expect(!!item.external, item.to).toBe(!item.to.startsWith("/settings"));
        expect(isOutbound(item), item.to).toBe(!!item.external);
      }
    }
  });
});

describe("work prompt 23: configuration filed where people look", () => {
  const titles = (u: CurrentUser) =>
    visibleNav(u).map((g) => [g.title, g.items.map((i) => i.label)] as const);

  it("groupForPath still resolves every route in SETTINGS_NAV, including the moved ones", () => {
    for (const group of SETTINGS_NAV) {
      for (const item of group.items) {
        expect(groupForPath(item.to, visibleNav(makeOwner()))?.title).toBe(group.title);
      }
    }
    expect(groupForPath("/settings/leave-types", visibleNav(makeOwner()))?.title).toBe("Leave");
    expect(groupForPath("/settings/shifts", visibleNav(makeOwner()))?.title).toBe("Attendance");
  });

  it("Leave types sits in Leave and not in Attendance; Shifts sits in Attendance", () => {
    const groups = Object.fromEntries(titles(makeOwner()));
    // WP38 adds "Optional holidays" to Leave on purpose (the yearly limit lives beside Holidays).
    expect(groups["Leave"]).toEqual(["Leave types", "Leave year", "Holidays", "Optional holidays"]);
    // WP37 adds "Shift rotation and roster" to Attendance on purpose (rotations live beside Shifts).
    expect(groups["Attendance"]).toEqual([
      "Work week and hours",
      "Policies and calendars",
      "Shifts",
      "Shift rotation and roster",
    ]);
  });

  it("gating is unchanged: each moved item asks the same key its screen and API use", () => {
    const item = (to: string) => SETTINGS_NAV.flatMap((g) => g.items).find((i) => i.to === to);
    expect(item("/settings/leave-types")).toMatchObject({ key: "time_leave.leave_types", min: "configure" });
    expect(item("/settings/leave")).toMatchObject({ key: "time_leave.leave_types", min: "configure" });
    expect(item("/settings/shifts")).toMatchObject({ key: "time_leave.shifts", min: "configure" });

    // view-only on both keys (the employee default) sees neither; configure sees both.
    const viewer = makeEmployee({
      "time_leave.leave_types": { level: "view", scope: "company" },
      "time_leave.shifts": { level: "view", scope: "company" },
    });
    const labels = (u: CurrentUser) => visibleNav(u).flatMap((g) => g.items.map((i) => i.label));
    expect(labels(viewer)).not.toContain("Leave types");
    expect(labels(viewer)).not.toContain("Shifts");
    const configurer = makeEmployee({
      "time_leave.leave_types": { level: "configure", scope: "company" },
      "time_leave.shifts": { level: "configure", scope: "company" },
    });
    expect(labels(configurer)).toEqual(expect.arrayContaining(["Leave types", "Leave year", "Shifts"]));
    expect(labels(makeOwner())).toEqual(expect.arrayContaining(["Leave types", "Shifts"]));
  });
});

describe("9A D1: the scope navbar sits flush under the top bar", () => {
  it("is drawn outside <main>, so main's padding never opens a gap above it", () => {
    mockUser = makeEmployee({ "payroll.payslips": { level: "view", scope: "own" } });
    renderWithRouter(<AppLayout><p>page body</p></AppLayout>, "/payroll/payslip");
    const scopeNav = screen.getByRole("navigation", { name: "Payroll sections" });
    const main = screen.getByRole("main");
    expect(main.contains(scopeNav)).toBe(false);
    expect(main).toHaveTextContent("page body");
  });
});
