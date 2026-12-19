import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import type { CurrentUser, UserRole } from "../auth-context";
import { RailFlyout } from "../RailFlyout";
import { MODULE_NAV, moduleEntry, rememberModuleAddress } from "../moduleNav";
import { DEFAULT_GRANTS } from "../../test-utils/defaultGrants";

/** Package 9A Parts A and C: the rail's hover / keyboard flyout and default landing. */

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({ user: mockUser, status: "authenticated" }),
}));

function person(role: UserRole): CurrentUser {
  return {
    id: `usr-${role}`,
    email: `${role}@example.com`,
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-me", first_name: "Pat", last_name: "Person" },
    permissions: [],
    grants: DEFAULT_GRANTS[role],
  } as unknown as CurrentUser;
}

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderRail(start = "/dashboard") {
  return render(
    <MemoryRouter initialEntries={[start]}>
      <Routes>
        <Route
          path="*"
          element={
            <>
              <RailFlyout to="/payroll/payslip" label="Payroll">
                <a href="/payroll/payslip">Payroll</a>
              </RailFlyout>
              <Where />
            </>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("RailFlyout", () => {
  beforeEach(() => {
    mockUser = null;
    window.sessionStorage.clear();
  });

  it("A3: hover Payroll → Company Payroll → Salary Structures navigates and closes", async () => {
    mockUser = person("hr_admin");
    renderRail();
    await userEvent.hover(screen.getByRole("link", { name: "Payroll" }));

    const card = screen.getByRole("menu", { name: "Payroll navigation" });
    const scopes = within(card).getAllByRole("menuitem").filter((n) => n.dataset.flyoutCol === "scopes");
    expect(scopes.map((s) => s.textContent?.replace("›", "").trim())).toEqual([
      "My Pay",
      "Company Payroll",
    ]);

    await userEvent.hover(within(card).getByRole("menuitem", { name: /Company Payroll/ }));
    await userEvent.click(within(card).getByRole("menuitem", { name: "Salary Structures" }));

    expect(screen.getByTestId("where").textContent).toBe("/payroll/setup");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("A5: an employee sees only what they can open; no company payroll", async () => {
    mockUser = person("employee");
    renderRail();
    await userEvent.hover(screen.getByRole("link", { name: "Payroll" }));
    const card = screen.getByRole("menu", { name: "Payroll navigation" });
    expect(within(card).queryByRole("menuitem", { name: /Company Payroll/ })).toBeNull();
    expect(within(card).queryByRole("menuitem", { name: "Pay Run" })).toBeNull();
    expect(within(card).getByRole("menuitem", { name: "My payslips" })).toBeInTheDocument();
  });

  it("A6: keyboard — Enter opens, arrows move, Escape closes and returns focus", async () => {
    mockUser = person("hr_admin");
    renderRail();
    const trigger = screen.getByRole("link", { name: "Payroll" });
    trigger.focus();
    await userEvent.keyboard("{Enter}");
    const card = await screen.findByRole("menu", { name: "Payroll navigation" });
    await vi.waitFor(() =>
      expect(document.activeElement?.textContent).toContain("My Pay"),
    );

    await userEvent.keyboard("{ArrowDown}");
    expect(document.activeElement?.textContent).toContain("Company Payroll");
    await userEvent.keyboard("{ArrowRight}");
    await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("Salary Structures"));
    await userEvent.keyboard("{ArrowDown}");
    expect(document.activeElement?.textContent).toBe("Pay Run");

    await userEvent.keyboard("{Escape}");
    expect(card).not.toBeInTheDocument();
    expect(document.activeElement).toBe(trigger);
    expect(screen.getByTestId("where").textContent).toBe("/dashboard");
  });

  it("C1 + C3: a module opens on its first visible item, then where the person was", () => {
    const payroll = MODULE_NAV.find((m) => m.id === "payroll")!;
    expect(moduleEntry(person("hr_admin"), payroll)).toBe("/payroll/payslip");
    expect(moduleEntry(person("employee"), payroll)).toBe("/payroll/payslip");

    rememberModuleAddress("payroll", "/payroll/run");
    expect(moduleEntry(person("hr_admin"), payroll)).toBe("/payroll/run");
    // An address the person cannot open is never returned to.
    expect(moduleEntry(person("employee"), payroll)).toBe("/payroll/payslip");
  });
});
