import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { PayrollDashboardPage } from "../pages/PayrollDashboardPage";
import * as api from "../api/dashboard";
import * as steps from "../api/payrunSteps";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 9 Part E screen. Only the network layer is mocked; every figure comes from it. */

const DASH: api.PayrollDashboard = {
  period: {
    run_id: "r1",
    year: 2026,
    month: 11,
    period_start: "2026-11-01",
    period_end: "2026-11-30",
    status: "approved",
    steps_done: 6,
    steps_total: 6,
    employees_in_run: 3,
    processed: 3,
    eligible: 4,
    cost: { gross: "150000.00", employer_contributions: "10800.00", total: "160800.00" },
  },
  waiting: [
    { key: "cannot_process", label: "Salaries that cannot process", count: 0, link: "/payroll/run" },
    { key: "claims", label: "Claims awaiting approval", count: 2, link: "/payroll/reimbursements" },
  ],
  trend: [
    { run_id: "r0", year: 2026, month: 10, total_cost: "150000.00", headcount: 3, cost_per_head: "50000.00" },
    { run_id: "r1", year: 2026, month: 11, total_cost: "160800.00", headcount: 3, cost_per_head: "53600.00" },
  ],
  by_department: [{ id: "d1", name: "Engineering", total_cost: "100000.00", headcount: 2 }],
  by_location: [{ id: "l1", name: "Pune", total_cost: "160800.00", headcount: 3 }],
  split: { earnings: "150000.00", deductions: "12000.00", contributions: "10800.00" },
  statutory: [
    { component: "EPF", amount: "21600.00", employees: 3, due_date: "2026-12-15", overdue: true },
    { component: "PT", amount: "600.00", employees: 3, due_date: null, overdue: false },
  ],
  joiners: [{ employee_id: "e9", employee_code: "E009", name: "Neel Joshi", on: "2026-11-10" }],
  leavers: [],
};

const ROWS: api.DashboardRow[] = [
  { employee_id: "e1", employee_code: "E001", name: "Asha Rao", department: "Engineering", location: "Pune", gross: "50000.00", employer_contributions: "3600.00", total_cost: "53600.00" },
];

function renderIt() {
  render(
    <MemoryRouter>
      <PayrollDashboardPage />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", role: "hr_admin", company_id: "c", locale: { currency: "INR", number_locale: "en-IN" } } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(api, "fetchPayrollDashboard").mockResolvedValue(DASH);
  vi.spyOn(api, "fetchDashboardRows").mockResolvedValue(ROWS);
  vi.spyOn(steps, "fetchNetSalaryReview").mockResolvedValue([
    { employee_id: "e1", previous_gross: "45000.00", previous_payable_days: "30", previous_lop_days: "0", current_gross: "50000.00", current_payable_days: "30", current_lop_days: "0", percent_change: "11.11", reasons: ["Salary revised"], period_year: 2026, period_month: 11 },
  ]);
  vi.spyOn(hrApi, "listDepartments").mockResolvedValue({ items: [{ id: "d1", name: "Engineering" }], total: 1, page: 1, pages: 1, limit: 100 } as unknown as Awaited<ReturnType<typeof hrApi.listDepartments>>);
  vi.spyOn(identityApi, "listLocations").mockResolvedValue([]);
});

describe("Payroll dashboard (L22)", () => {
  it("shows the period, the cost equation and the waiting counts the server sent, zero as zero", async () => {
    renderIt();
    expect(await screen.findByText("This period — Nov 2026")).toBeInTheDocument();
    expect(screen.getByTestId("cost-equation")).toHaveTextContent(/1,50,000.*10,800.*1,60,800/);
    expect(screen.getByText("3 / 4")).toBeInTheDocument();
    expect(within(screen.getByTestId("waiting-cannot_process")).getByText("0")).toBeInTheDocument();
    expect(screen.getByTestId("waiting-claims")).toHaveAttribute("href", "/payroll/reimbursements");
  });

  it("every figure follows the filter: changing department asks the server again", async () => {
    const user = userEvent.setup();
    renderIt();
    await screen.findByText("This period — Nov 2026");
    await user.selectOptions(screen.getByRole("combobox", { name: "Department" }), "d1");
    expect(api.fetchPayrollDashboard).toHaveBeenLastCalledWith({ department_id: "d1" });
  });

  it("a chart opens the rows behind it", async () => {
    const user = userEvent.setup();
    renderIt();
    await user.click(await screen.findByRole("button", { name: /Engineering: .*1,00,000.*2 people/ }));
    expect(api.fetchDashboardRows).toHaveBeenLastCalledWith({ department_id: "d1", run_id: "r1" });
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Asha Rao")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /Oct 2026: .*1,50,000.00, 3 people/ }));
    expect(api.fetchDashboardRows).toHaveBeenLastCalledWith({ run_id: "r0" });
  });

  it("movement names people with the reason; liabilities mark overdue and unset due days", async () => {
    renderIt();
    expect(await screen.findByText("Asha Rao (E001)")).toBeInTheDocument();
    expect(screen.getByText("Salary revised")).toBeInTheDocument();
    expect(screen.getByText(/2026-12-15 · overdue/)).toHaveClass("text-danger");
    expect(screen.getByText("Due day not set")).toBeInTheDocument();
    expect(screen.getByText(/Neel Joshi/)).toBeInTheDocument();
  });

  it("no run yet shows an empty state, not zeros", async () => {
    vi.spyOn(api, "fetchPayrollDashboard").mockResolvedValue({ ...DASH, period: null, trend: [], waiting: [], statutory: [], joiners: [], leavers: [], split: null, by_department: [], by_location: [] });
    renderIt();
    expect(await screen.findByText("No pay run yet")).toBeInTheDocument();
  });
});
