import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, AxiosHeaders } from "axios";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ToastProvider } from "../../../app/toast-context";
import { PayrollOutcome } from "../components/PayrollOutcome";
import * as outcomeApi from "../api/runOutcome";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 9 Part A screen. Only the network layer is mocked; every figure comes from it. */

const OUTCOME: outcomeApi.RunOutcome = {
  run_id: "r1",
  year: 2026,
  month: 11,
  payables: {
    bank_transfer: "91000.00",
    bank_transfer_employees: 2,
    left_out_employees: 1,
    left_out_amount: "30000.00",
    total: "91000.00",
  },
  tax: { amount: "4200.00", employees: 2 },
  contributions: [
    {
      component: "EPF",
      employee_share: "3600.00",
      employer_share: "3600.00",
      other_charges: "150.00",
      total: "7350.00",
      employees: 2,
    },
    {
      component: "PT",
      employee_share: "400.00",
      employer_share: "0.00",
      other_charges: "0.00",
      total: "400.00",
      employees: 2,
    },
  ],
};

const SUMMARY: outcomeApi.ContributionSummary = {
  component: "EPF",
  employee_share: "3600.00",
  employer_share: "3600.00",
  other_charges: "150.00",
  total: "7350.00",
  rows: [
    {
      employee_id: "e1",
      employee_code: "E001",
      name: "Asha Rao",
      employee_share: "1800.00",
      employer_share: "1800.00",
      other_charges: "75.00",
      total: "3675.00",
    },
  ],
};

function renderIt() {
  render(
    <ToastProvider>
      <PayrollOutcome runId="r1" periodLabel="Nov-2026" paymentsAnchor="pay" />
    </ToastProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      role: "hr_admin",
      company_id: "c",
      locale: { currency: "INR", number_locale: "en-IN" },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(outcomeApi, "fetchRunOutcome").mockResolvedValue(OUTCOME);
});

describe("Payroll outcome (P49)", () => {
  it("shows one block per component the server returned, with the server's figures", async () => {
    renderIt();
    const pay = await screen.findByTestId("outcome-payables");
    expect(within(pay).getAllByText(/91,000/)).toHaveLength(2); // bank transfer and total
    expect(within(pay).getByText("Not in the payment file")).toBeInTheDocument();
    expect(within(pay).getByRole("button", { name: "Manage Payments" })).toBeInTheDocument();
    expect(within(screen.getByTestId("outcome-tax")).getByText(/4,200/)).toBeInTheDocument();
    const epf = screen.getByTestId("outcome-EPF");
    expect(within(epf).getByText(/7,350/)).toBeInTheDocument();
    expect(within(epf).getByText(/150/)).toBeInTheDocument();
    expect(screen.getByTestId("outcome-PT")).toBeInTheDocument();
    // No block for a component the server did not return.
    expect(screen.queryByTestId("outcome-ESI")).not.toBeInTheDocument();
    // No payslip link until the payslip section exists (Rule 14).
    expect(screen.queryByRole("button", { name: "Manage PaySlip" })).not.toBeInTheDocument();
  });

  it("View Summary opens the people behind one block", async () => {
    const user = userEvent.setup();
    const get = vi.spyOn(outcomeApi, "fetchContributionSummary").mockResolvedValue(SUMMARY);
    renderIt();
    const epf = await screen.findByTestId("outcome-EPF");
    await user.click(within(epf).getByRole("button", { name: "View Summary" }));
    expect(get).toHaveBeenCalledWith("r1", "EPF");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Asha Rao")).toBeInTheDocument();
    expect(within(dialog).getByText(/3,675/)).toBeInTheDocument();
  });

  it("View Pay Register downloads the register for this run", async () => {
    const user = userEvent.setup();
    const dl = vi.spyOn(outcomeApi, "downloadPayRegister").mockResolvedValue();
    renderIt();
    await user.click(await screen.findByRole("button", { name: "View Pay Register" }));
    expect(dl).toHaveBeenCalledWith("r1");
  });

  it("a server refusal is shown, not a blank block", async () => {
    vi.spyOn(outcomeApi, "fetchRunOutcome").mockRejectedValue(
      new AxiosError("Conflict", "ERR_BAD_REQUEST", undefined, null, {
        status: 409,
        statusText: "Conflict",
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: { error: { code: "conflict", message: "The payroll outcome is shown once the run is finalized." } },
      }),
    );
    renderIt();
    expect(await screen.findByRole("alert")).toHaveTextContent(/once the run is finalized/);
  });
});
