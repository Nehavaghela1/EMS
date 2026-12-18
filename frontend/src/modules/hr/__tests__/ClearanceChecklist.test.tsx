import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ClearanceChecklistCard } from "../components/ClearanceChecklistCard";
import { ClearanceChecklistPage } from "../../settings/pages/ClearanceChecklistPage";
import * as hrApi from "../api";
import * as AuthContextModule from "../../../app/auth-context";

describe("Phase 6 offboarding: clearance checklists", () => {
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
  });

  it("HR adds an item to one clearance and removes another", async () => {
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listChecklistItems").mockResolvedValue([{ id: "i1", function: "it", label: "Laptop returned" }]);
    const add = vi.spyOn(hrApi, "addChecklistItem").mockResolvedValue({ id: "i2", function: "finance", label: "Loan cleared" });
    const remove = vi.spyOn(hrApi, "removeChecklistItem").mockResolvedValue();
    render(
      <MemoryRouter>
        <ClearanceChecklistPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText("Laptop returned")).toBeInTheDocument();
    expect(screen.getAllByText(/no items: a plain sign-off/i)).toHaveLength(2);
    await user.type(screen.getByLabelText("New Finance item"), "  Loan cleared ");
    await user.click(screen.getByRole("button", { name: "Add to Finance" }));
    expect(add).toHaveBeenCalledWith("finance", "Loan cleared", null);
    await user.click(screen.getByRole("button", { name: "Remove Laptop returned" }));
    expect(remove).toHaveBeenCalledWith("i1");
  });

  it("a signer ticks an item", async () => {
    const user = userEvent.setup();
    vi.spyOn(hrApi, "getEmployeeChecklist").mockResolvedValue([
      { item_id: "i1", function: "it", label: "Laptop returned", ticked: false, ticked_at: null },
    ]);
    const tick = vi.spyOn(hrApi, "tickChecklistItem").mockResolvedValue([
      { item_id: "i1", function: "it", label: "Laptop returned", ticked: true, ticked_at: "2026-12-10T00:00:00Z" },
    ]);
    render(<ClearanceChecklistCard employeeId="e1" />);
    const box = await screen.findByRole("checkbox", { name: /IT: Laptop returned/ });
    await user.click(box);
    expect(tick).toHaveBeenCalledWith("e1", "i1", true);
    expect(await screen.findByRole("checkbox", { name: /IT: Laptop returned/ })).toBeChecked();
  });

  it("shows nothing when the viewer has no checklist", async () => {
    vi.spyOn(hrApi, "getEmployeeChecklist").mockRejectedValue(new Error("403"));
    const { container } = render(<ClearanceChecklistCard employeeId="e1" />);
    await new Promise((r) => setTimeout(r, 0));
    expect(container).toBeEmptyDOMElement();
  });

  it("HR adds a department-specific item", async () => {
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listChecklistItems").mockResolvedValue([]);
    vi.spyOn(hrApi, "listDepartments").mockResolvedValue({
      items: [{ id: "dept-1", name: "Engineering", parent_id: null, head_id: null, is_active: true }],
    } as any);
    const add = vi.spyOn(hrApi, "addChecklistItem").mockResolvedValue({
      id: "i3",
      function: "it",
      label: "GitHub access revoked",
      department_id: "dept-1",
    });
    render(
      <MemoryRouter>
        <ClearanceChecklistPage />
      </MemoryRouter>,
    );
    await user.selectOptions(await screen.findByLabelText("Scope"), "dept-1");
    await user.type(screen.getByLabelText("New IT item"), "GitHub access revoked");
    await user.click(screen.getByRole("button", { name: "Add to IT" }));
    expect(add).toHaveBeenCalledWith("it", "GitHub access revoked", "dept-1");
  });
});
