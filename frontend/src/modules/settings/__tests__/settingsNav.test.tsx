import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SETTINGS_NAV, groupForPath, visibleNav } from "../layout/settingsNav";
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
        const found = groupForPath(owner, item.to);
        expect(found?.title).toBe(group.title);
      }
    }
  });

  it("returns undefined for a non-settings path", () => {
    const owner = makeOwner();
    expect(groupForPath(owner, "/dashboard")).toBeUndefined();
    expect(groupForPath(owner, "/employees")).toBeUndefined();
    expect(groupForPath(owner, "/payroll/run")).toBeUndefined();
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

    const overtimeTab = screen.getByRole("tab", { name: "Overtime" });
    expect(overtimeTab).toHaveAttribute("aria-current", "page");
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
    expect(screen.queryByRole("tablist")).toBeNull();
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

    expect(screen.getByRole("link", { name: "Company" })).toBeInTheDocument();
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

      for (const item of group.items) {
        const tab = screen.getByRole("tab", {
          name: externalPaths.includes(item.to)
            ? new RegExp(`^${item.label}\\s*opens outside Settings$`)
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

describe("work prompt 23: configuration filed where people look", () => {
  const titles = (u: CurrentUser) =>
    visibleNav(u).map((g) => [g.title, g.items.map((i) => i.label)] as const);

  it("groupForPath still resolves every route in SETTINGS_NAV, including the moved ones", () => {
    for (const group of SETTINGS_NAV) {
      for (const item of group.items) {
        expect(groupForPath(makeOwner(), item.to)?.title).toBe(group.title);
      }
    }
    expect(groupForPath(makeOwner(), "/settings/leave-types")?.title).toBe("Leave");
    expect(groupForPath(makeOwner(), "/shifts")?.title).toBe("Attendance");
  });

  it("Leave types sits in Leave and not in Attendance; Shifts sits in Attendance", () => {
    const groups = Object.fromEntries(titles(makeOwner()));
    expect(groups["Leave"]).toEqual(["Leave types", "Leave year", "Holidays"]);
    expect(groups["Attendance"]).toEqual(["Work week and hours", "Policies and calendars", "Shifts"]);
  });

  it("gating is unchanged: each moved item asks the same key its screen and API use", () => {
    const item = (to: string) => SETTINGS_NAV.flatMap((g) => g.items).find((i) => i.to === to);
    expect(item("/settings/leave-types")).toMatchObject({ key: "time_leave.leave_types", min: "configure" });
    expect(item("/settings/leave")).toMatchObject({ key: "time_leave.leave_types", min: "configure" });
    expect(item("/shifts")).toMatchObject({ key: "time_leave.shifts", min: "configure" });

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
