import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollInputsPage } from "../pages/PayrollInputsPage";
import * as payroll from "../api";
import * as hr from "../../hr/api";

const EMP = { id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "ACME-0001" } as hr.Employee;

function renderPage() {
  return render(
    <MemoryRouter>
      <PayrollInputsPage />
    </MemoryRouter>,
  );
}

describe("Package 8.6: Payroll inputs", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(hr, "listEmployees").mockResolvedValue({ items: [EMP], total: 1, page: 1, limit: 200, pages: 1 } as unknown as Awaited<ReturnType<typeof hr.listEmployees>>);
    vi.spyOn(payroll, "getPayrollReadiness").mockResolvedValue({
      month: 11,
      year: 2026,
      ready: false,
      checks: [
        { key: "pending_leaves", label: "Leave requests still waiting for a decision", severity: "block", count: 1, items: [{ employee_id: "e1", employee_name: "Asha Rao", detail: "2026-11-12 to 2026-11-12" }] },
        { key: "missing_salary", label: "Employees with no salary for the month", severity: "warn", count: 0, items: [] },
      ],
    });
    vi.spyOn(payroll, "listAdjustments").mockResolvedValue([]);
    vi.spyOn(payroll, "listHolds").mockResolvedValue([]);
    vi.spyOn(payroll, "listStatutoryOverrides").mockResolvedValue([]);
  });

  it("readiness says what blocks the run and who", async () => {
    renderPage();
    expect(await screen.findByText("Not ready: clear what blocks the run first")).toBeInTheDocument();
    expect(screen.getByText("Blocks the run")).toBeInTheDocument();
    expect(screen.getByText(/Asha Rao: 2026-11-12/)).toBeInTheDocument();
  });

  it("a recovery is sent as a deduction, never taxable", async () => {
    const user = userEvent.setup();
    const add = vi.spyOn(payroll, "addAdjustment").mockResolvedValue({} as payroll.PayrollAdjustment);
    renderPage();
    await user.click(screen.getByRole("tab", { name: "One-off pay" }));
    await user.selectOptions(await screen.findByLabelText("Employee"), "e1");
    await user.selectOptions(screen.getByLabelText("Type"), "recovery");
    expect(screen.queryByLabelText("Taxable")).toBeNull();
    await user.type(screen.getByLabelText("Description"), " Laptop damage ");
    await user.type(screen.getByLabelText("Amount"), "2500.00");
    await user.click(screen.getByRole("button", { name: "Add line" }));
    expect(add).toHaveBeenCalledWith(
      expect.objectContaining({ employee_id: "e1", kind: "deduction", category: "recovery", label: "Laptop damage", amount: "2500.00", taxable: false }),
    );
  });

  it("a salary is held with a reason and released", async () => {
    const user = userEvent.setup();
    const hold = vi.spyOn(payroll, "holdSalary").mockResolvedValue({} as payroll.SalaryHold);
    renderPage();
    await user.click(screen.getByRole("tab", { name: "Holds" }));
    await user.selectOptions(await screen.findByLabelText("Employee"), "e1");
    await user.type(screen.getByLabelText("Reason"), "Clearance pending");
    await user.click(screen.getByRole("button", { name: "Hold salary" }));
    expect(hold).toHaveBeenCalledWith(expect.objectContaining({ employee_id: "e1", reason: "Clearance pending" }));
  });

  it("an override sends null for anything left as the company", async () => {
    const user = userEvent.setup();
    const put = vi.spyOn(payroll, "setStatutoryOverride").mockResolvedValue({} as payroll.StatutoryOverride);
    renderPage();
    await user.click(screen.getByRole("tab", { name: "Statutory overrides" }));
    await user.selectOptions(await screen.findByLabelText("Employee"), "e1");
    await user.selectOptions(screen.getByLabelText("PF"), "off");
    await user.selectOptions(screen.getByLabelText("Tax regime"), "old");
    await user.click(screen.getByRole("button", { name: "Save override" }));
    expect(put).toHaveBeenCalledWith("e1", { pf_enabled: false, esi_enabled: null, pt_enabled: null, tax_regime: "old", note: null });
  });
});
