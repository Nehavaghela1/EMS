import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { OvertimePage } from "../pages/OvertimePage";
import * as payroll from "../../payroll/api";
import * as hr from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

function renderPage() {
  return render(
    <MemoryRouter>
      <OvertimePage />
    </MemoryRouter>,
  );
}

describe("Package 8.8: Overtime screen", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // The owner: every grant (UI-01 gates each control on its permission).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u1", email: "o@acme.test", role: "owner", company_id: "c1", is_active: true, must_change_password: false, employee: null, permissions: [] } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.spyOn(payroll, "listOvertimePolicies").mockResolvedValue([]);
    vi.spyOn(hr, "listGroups").mockResolvedValue([
      { id: "g1", name: "Factory floor", description: null, match: "any", is_system: false, member_count: 2 },
    ]);
    vi.spyOn(hr, "listGroupMembers").mockResolvedValue({
      items: [{ id: "e1", employee_code: "ACME-0001", name: "Asha Rao", department_id: null, position: null }],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
    } as unknown as Awaited<ReturnType<typeof hr.listGroupMembers>>);
  });

  it("a group policy shows who it covers and is saved with its group", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(payroll, "createOvertimePolicy").mockResolvedValue({} as payroll.OvertimePolicy);
    renderPage();
    await user.type(await screen.findByLabelText("Name"), "Factory 1.5x");
    await user.selectOptions(screen.getByLabelText("Multiplier"), "1.5");
    await user.selectOptions(screen.getByLabelText("Wage base"), "basic");
    await user.selectOptions(screen.getByLabelText("Group"), "g1");
    expect(await screen.findByText("Asha Rao (ACME-0001)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Factory 1.5x", multiplier: "1.5", wage_base: "basic", group_id: "g1" }),
    );
  });

  it("the company default has no group", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(payroll, "createOvertimePolicy").mockResolvedValue({} as payroll.OvertimePolicy);
    renderPage();
    await user.type(await screen.findByLabelText("Name"), "Everyone else");
    await user.selectOptions(screen.getByLabelText("Group"), "g1");
    await user.click(screen.getByLabelText("Company default"));
    expect(screen.getByLabelText("Group")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(create).toHaveBeenCalledWith(expect.objectContaining({ group_id: null }));
  });
});
