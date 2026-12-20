import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { SettingsLayout } from "../layout/SettingsLayout";
import { SETTINGS_NAV, groupForPath } from "../layout/settingsNav";
import { CompanyProfileSettings, NoticePeriodSettings } from "../pages/ModuleSettingsPages";
import * as AuthContextModule from "../../../app/auth-context";
import * as apiModule from "../../identity/api";
import type { CompanySetting } from "../../identity/api";

/** Package 10.1: the Settings area's own menu, and one page per module. */

type Grants = NonNullable<AuthContextModule.CurrentUser["grants"]>;

function as(role: AuthContextModule.UserRole, grants: Grants = {}) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u", email: "x@acme.com", role, company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [], grants },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <SettingsLayout>
        <p>page</p>
      </SettingsLayout>
    </MemoryRouter>,
  );
  const nav = screen.getByRole("navigation", { name: "Settings" });
  const tabs = within(nav).getAllByRole("tab");
  return {
    tabs: tabs.map((t) => t.textContent),
    selected: tabs.filter((t) => t.getAttribute("aria-selected") === "true").map((t) => t.textContent),
    items: within(nav).queryAllByRole("listitem").map((li) => li.textContent?.replace(/\u00a0↗|, opens outside Settings/g, "").trim()),
    current: within(nav).queryAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent),
  };
}

describe("10.1c groupForPath", () => {
  it("finds the group of every item in the menu", () => {
    for (const group of SETTINGS_NAV) {
      for (const item of group.items) {
        expect(groupForPath(item.to)?.title, item.to).toBe(group.title);
      }
    }
  });

  it("puts a page under an item with that item's group, and ignores a trailing slash", () => {
    expect(groupForPath("/settings/locations/new")?.title).toBe("Company");
    expect(groupForPath("/settings/locations/abc/edit")?.title).toBe("Company");
    expect(groupForPath("/settings/overtime/")?.title).toBe("Payroll");
    expect(groupForPath("/settings/account")?.title).toBe("My account");
    // Package 11: /settings is the grid of boxes, not a tab of the two-row menu.
    expect(groupForPath("/settings")).toBeUndefined();
    expect(groupForPath("/employees")).toBeUndefined();
  });
});

describe("10.1 Settings area", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("the owner sees every group as a tab, in order, with the short names", () => {
    as("owner");
    const { tabs } = open("/settings");
    expect(tabs).toEqual(["My account", "Company", "People", "Attendance", "Leave", "Payroll", "Performance", "Workplace", "Security"]);
  });

  it("a deep link to a non-first item opens its tab with that item active", () => {
    as("owner");
    const nav = open("/settings/overtime");
    expect(nav.selected).toEqual(["Payroll"]);
    expect(nav.current).toEqual(["Overtime"]);
    expect(nav.items).toEqual([
      "Pay basis and raises",
      "Run checks",
      "Structures and statutory",
      "Overtime",
      "Payslip and letter templates",
      "Employee payroll portal",
    ]);
  });

  it("a page below an item keeps that item active", () => {
    as("owner");
    const nav = open("/settings/locations/new");
    expect(nav.selected).toEqual(["Company"]);
    expect(nav.current).toEqual(["Locations"]);
  });

  // Neha (14 Dec 2026): pages opened from Settings stay inside Settings, so the tabs stay
  // on screen. Departments, Shifts, Holidays and Structures no longer leave with an arrow.
  it("opens Departments, Shifts, Holidays and Structures inside Settings, with no arrow", () => {
    as("owner");
    open("/settings/employee-codes");
    const departments = screen.getByRole("link", { name: "Departments" });
    expect(departments).not.toHaveTextContent("↗");
    expect(departments).toHaveAttribute("href", "/settings/departments");
  });

  it("left and right arrows move between tabs", async () => {
    as("owner");
    open("/settings/overtime");
    const payroll = screen.getByRole("tab", { name: "Payroll" });
    payroll.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Performance" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Leave" })).toHaveFocus();
  });

  it("a page in a group the person cannot open falls back to the first tab", () => {
    as("hr_admin", { "payroll.overtime": { level: "configure", scope: "company", mode: "direct" } });
    expect(open("/settings/company").selected).toEqual(["My account"]);
  });

  it("an employee sees only their own account, as one tab", () => {
    as("employee", { "payroll.payslips": { level: "view", scope: "own", mode: "direct" } });
    const nav = open("/settings");
    expect(nav.tabs).toEqual(["My account"]);
    expect(nav.items).toEqual(["Profile and password", "Sign-in security"]);
  });

  it("a group with no permitted item has no tab; a single-item group has no second row", () => {
    as("hr_admin", {
      "payroll.overtime": { level: "configure", scope: "company", mode: "direct" },
      "payroll.runs": { level: "operate", scope: "company", mode: "direct" },
      "company.permissions": { level: "view", scope: "company", mode: "direct" },
      "payroll.structures": { level: "view", scope: "company", mode: "direct" },
    });
    const nav = open("/settings/permissions");
    expect(nav.tabs).toEqual(["My account", "Payroll", "Security"]);
    // Security holds only Roles and permissions for this person: no second row.
    expect(nav.selected).toEqual(["Security"]);
    expect(nav.items).toEqual([]);
    cleanup();
    const payroll = open("/settings/overtime");
    // Structures need "Set up"; a view-only grant does not open them.
    expect(payroll.items).toEqual(["Run checks", "Overtime"]);
  });

  it("a module page shows only its own settings, without the company profile", async () => {
    as("owner");
    vi.spyOn(apiModule, "getMyCompany").mockResolvedValue({ id: "c", name: "Acme", code: "ACME", email: "a@acme.com", industry: null, country: "IN", status: "active", address: null, city: null, state: null, pincode: null, created_at: "" } as never);
    const setting = (key: string, label: string, section: string): CompanySetting => ({
      key, label, section, description: "", type: "integer", choices: [], minimum: null, maximum: null,
      value: 30, default: 30, is_overridden: false, editable: true,
    });
    vi.spyOn(apiModule, "getCompanySettings").mockResolvedValue([
      setting("hr.notice_period_days_l1", "Notice period, L1", "notice_period"),
      setting("leave.year_start_month", "Leave year starts in", "leave_year"),
    ]);
    render(
      <MemoryRouter>
        <NoticePeriodSettings />
      </MemoryRouter>,
    );
    expect(await screen.findByLabelText("Notice period, L1")).toBeInTheDocument();
    // Rule A2: the sub-navbar names the page, so its only card carries no repeating title.
    expect(screen.queryByRole("heading", { name: "Notice periods" })).toBeNull();
    expect(screen.queryByLabelText("Leave year starts in")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Company", level: 2 })).toBeNull();
  });

  it("9A D3: notice periods live on exactly one settings page, never on the company page", async () => {
    as("owner");
    vi.spyOn(apiModule, "getMyCompany").mockResolvedValue({ id: "c", name: "Acme", code: "ACME", email: "a@acme.com", industry: null, country: "IN", status: "active", address: null, city: null, state: null, pincode: null, created_at: "" } as never);
    const setting = (key: string, label: string, section: string): CompanySetting => ({
      key, label, section, description: "", type: "integer", choices: [], minimum: null, maximum: null,
      value: 30, default: 30, is_overridden: false, editable: true,
    });
    vi.spyOn(apiModule, "getCompanySettings").mockResolvedValue([
      setting("hr.notice_period_days_l1", "Notice period, L1", "notice_period"),
      setting("locale.timezone", "Time zone", "locale"),
    ]);
    render(
      <MemoryRouter>
        <CompanyProfileSettings />
      </MemoryRouter>,
    );
    expect(await screen.findByLabelText("Time zone")).toBeInTheDocument();
    expect(screen.queryByLabelText("Notice period, L1")).toBeNull();
    const pages = SETTINGS_NAV.flatMap((g) => g.items.map((i) => i.label)).filter((l) => /notice/i.test(l));
    expect(pages).toEqual(["Notice periods"]);
  });
});
