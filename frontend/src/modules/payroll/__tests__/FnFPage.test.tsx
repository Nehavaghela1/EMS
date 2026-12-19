import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FnFPage } from "../pages/FnFPage";
import * as hr from "../../hr/api";
import * as payroll from "../api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 5 fixes 2–5: the F&F screen lists only people in a notice period (the
 * server's list), opens a statement, and downloads it. Only the network is mocked. */

function signIn() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-hr",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c",
      grants: { "hr.fnf": { level: "view", scope: "company", mode: "allow" } },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

const CASE: hr.FnFCase = {
  id: "e1",
  employee_code: "ACME-0001",
  name: "Asha Rao",
  department_name: "Sales",
  last_working_date: "2026-12-31",
  separation_type: "voluntary",
  it_clearance: true,
  hr_clearance: false,
  finance_clearance: false,
};

const STATEMENT = {
  employee_id: "e1",
  employee_name: "Asha Rao",
  last_working_date: "2026-12-31",
  notice_days_required: 30,
  notice_days_served: 30,
  notice_waived: false,
  notice_recovery_days: 0,
  notice_recovery_amount: "0.00",
  encashable_leave_days: "4",
  leave_encashment_amount: "6400.00",
  unpaid_salary_days: 12,
  unpaid_salary_amount: "19200.00",
  severance_pay: "0.00",
  pending_reimbursements: "0.00",
  gratuity_bonus: "0.00",
  asset_deductions: "1500.00",
  it_clearance: true,
  hr_clearance: false,
  finance_clearance: false,
  can_release_settlement: false,
  fnf_settled_at: null,
  total_settlement_amount: "24100.00",
} as hr.FnFSettlement;

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/payroll/fnf"]}>
        <FnFPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  signIn();
});

describe("F&F screen", () => {
  it("lists only the people the server returns as serving notice", async () => {
    vi.spyOn(hr, "listFnFCases").mockResolvedValue([CASE]);
    renderPage();

    const list = await screen.findByRole("region", { name: "People in a notice period" });
    expect(await within(list).findByRole("button", { name: /Asha Rao/ })).toBeInTheDocument();
    expect(within(list).getAllByRole("button")).toHaveLength(1);
  });

  it("says so when nobody is serving notice, and asks for no statement", async () => {
    vi.spyOn(hr, "listFnFCases").mockResolvedValue([]);
    const statement = vi.spyOn(hr, "getFnFSettlement");
    renderPage();

    expect(await screen.findByText(/Nobody is serving notice/)).toBeInTheDocument();
    expect(statement).not.toHaveBeenCalled();
  });

  it("opens the chosen person's statement with the server's amounts", async () => {
    vi.spyOn(hr, "listFnFCases").mockResolvedValue([CASE]);
    const statement = vi.spyOn(hr, "getFnFSettlement").mockResolvedValue(STATEMENT);
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: /Asha Rao/ }));

    const panel = screen.getByRole("region", { name: "Settlement statement" });
    expect(statement).toHaveBeenCalledWith("e1");
    const net = await within(panel).findByRole("row", { name: /Net settlement/ });
    expect(net).toHaveTextContent("24,100.00");
    expect(within(panel).getByRole("link", { name: "Open profile" })).toHaveAttribute("href", "/employees/e1");
  });

  it("downloads the statement as a file, with one button", async () => {
    vi.spyOn(hr, "listFnFCases").mockResolvedValue([CASE]);
    vi.spyOn(hr, "getFnFSettlement").mockResolvedValue(STATEMENT);
    const download = vi.spyOn(payroll, "downloadFinalSettlementStatement").mockResolvedValue(new Blob(["%PDF"]));
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: /Asha Rao/ }));
    const buttons = await screen.findAllByRole("button", { name: /Download statement/ });
    expect(buttons).toHaveLength(1);
    await user.click(buttons[0]);

    expect(download).toHaveBeenCalledWith("e1");
  });
});
