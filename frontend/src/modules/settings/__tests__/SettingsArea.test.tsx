import { render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { SettingsLayout } from "../layout/SettingsLayout";
import { visibleNav } from "../layout/settingsNav";
import { NoticePeriodSettings } from "../pages/ModuleSettingsPages";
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

function menu() {
  render(
    <MemoryRouter initialEntries={["/settings"]}>
      <SettingsLayout>
        <p>page</p>
      </SettingsLayout>
    </MemoryRouter>,
  );
  const tablist = screen.getByRole("tablist", { name: "My account" });
  expect(within(tablist).getAllByRole("tab").map((a) => a.textContent)).toEqual([
    "Profile and password",
    "Sign-in security",
  ]);
  return visibleNav(AuthContextModule.useAuth().user).flatMap((g) => g.items.map((i) => i.label));
}

describe("10.1 Settings area", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("the owner sees every module's settings", () => {
    as("owner");
    const links = menu();
    for (const label of ["Profile and locale", "Employee codes", "Work week and hours", "Leave year", "Overtime", "Approvals", "Roles and permissions"]) {
      expect(links).toContain(label);
    }
  });

  it("an employee sees only their own account", () => {
    as("employee", { "payroll.payslips": { level: "view", scope: "own", mode: "direct" } });
    expect(menu()).toEqual(["Profile and password", "Sign-in security"]);
  });

  it("HR sees what the owner granted, and only up to the level each page needs", () => {
    as("hr_admin", {
      "payroll.overtime": { level: "configure", scope: "company", mode: "direct" },
      "payroll.runs": { level: "operate", scope: "company", mode: "direct" },
      "company.permissions": { level: "view", scope: "company", mode: "direct" },
      "payroll.structures": { level: "view", scope: "company", mode: "direct" },
    });
    const links = menu();
    expect(links).toEqual(
      expect.arrayContaining(["Overtime", "Run checks", "Roles and permissions"]),
    );
    // Structures need "Set up"; a view-only grant does not open them.
    expect(links).not.toContain("Structures and statutory");
    expect(links).not.toContain("Company sign-in policy");
    expect(links).not.toContain("Approvals");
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
    expect(await screen.findByRole("heading", { name: "Notice periods", level: 2 })).toBeInTheDocument();
    expect(screen.getByLabelText("Notice period, L1")).toBeInTheDocument();
    expect(screen.queryByLabelText("Leave year starts in")).toBeNull();
    expect(screen.queryByRole("heading", { name: "Company", level: 2 })).toBeNull();
  });
});
