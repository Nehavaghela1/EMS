import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ToastProvider } from "../../../app/toast-context";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";
import { ManagePayments } from "../components/ManagePayments";
import * as batchApi from "../api/paymentBatches";
import * as payrollApi from "../api";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Package 9 Part B screen. Only the network layer is mocked; every figure comes from it. */

const PENDING: batchApi.PendingPayments = {
  amount: "91000.00",
  employees: 2,
  lines: [
    { employee_id: "e1", employee_code: "E001", name: "Asha Rao", amount: "45000.00" },
    { employee_id: "e2", employee_code: "E002", name: "Vikram Shah", amount: "46000.00" },
  ],
};

const BATCH: batchApi.PaymentBatchDetail = {
  id: "b1",
  payroll_run_id: "r1",
  name: "First half",
  description: null,
  account_bank_name: "HDFC Bank",
  account_last4: "7777",
  account_ifsc: "HDFC0001234",
  status: "not_paid",
  total_amount: "45000.00",
  employee_count: 1,
  marked_paid_at: null,
  created_at: "2026-12-20T00:00:00Z",
  instructions: [{ bank_name: "ICICI Bank", amount: "45000.00", employees: 1 }],
  employees: [
    {
      employee_id: "e1",
      employee_code: "E001",
      name: "Asha Rao",
      bank_name: "ICICI Bank",
      account_last4: "0123",
      ifsc_code: "ICIC0000001",
      amount: "45000.00",
    },
  ],
};

function renderIt(canOperate = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <ManagePayments runId="r1" periodLabel="Nov-2026" canOperate={canOperate} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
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
  vi.spyOn(batchApi, "fetchPendingPayments").mockResolvedValue(PENDING);
  vi.spyOn(batchApi, "listPaymentBatches").mockResolvedValue([]);
  vi.spyOn(batchApi, "fetchPaymentBatch").mockResolvedValue(BATCH);
  vi.spyOn(payrollApi, "getStatutoryConfig").mockResolvedValue({
    payout_bank_name: "HDFC Bank",
    payout_account_number: "********7777",
    payout_ifsc_code: "HDFC0001234",
    payout_enabled: true,
  } as unknown as payrollApi.StatutoryConfig);
});

describe("manage payments", () => {
  it("shows the server's pending figure and pays all at once by default", async () => {
    const create = vi.spyOn(batchApi, "createPaymentBatch").mockResolvedValue(BATCH);
    const user = userEvent.setup();
    renderIt();
    expect(await screen.findByTestId("pending-amount")).toHaveTextContent("91,000.00");
    expect(screen.getByText("Employee Payables — Nov-2026")).toBeInTheDocument();
    expect(screen.getByText("2 employees")).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Pay all pending Salaries at once/ })).toBeChecked();

    await user.click(screen.getByRole("button", { name: "Create Payment Batch" }));
    const drawer = await screen.findByRole("dialog", { name: "Create Payment Batch" });
    // The company account: bank, masked number, read-only bank name and IFSC.
    expect(within(drawer).getByLabelText(/Account Number/)).toHaveDisplayValue("HDFC Bank · ********7777");
    expect(within(drawer).getByLabelText("Bank Name")).toHaveAttribute("readonly");
    expect(within(drawer).getByLabelText("IFSC / routing code")).toHaveValue("HDFC0001234");

    await user.click(within(drawer).getByRole("button", { name: "Create" }));
    expect(within(drawer).getByText("Give the batch a name.")).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    await user.type(within(drawer).getByLabelText(/Batch Name/), "December salaries");
    await user.click(within(drawer).getByRole("button", { name: "Create" }));
    expect(create).toHaveBeenCalledWith("r1", { name: "December salaries", description: null });
  });

  it("in batches mode, picks who is paid", async () => {
    const create = vi.spyOn(batchApi, "createPaymentBatch").mockResolvedValue(BATCH);
    const user = userEvent.setup();
    renderIt();
    await user.click(await screen.findByRole("radio", { name: /Pay pending Salaries in Batches/ }));
    await user.click(screen.getByRole("button", { name: "Create Payment Batch" }));
    const drawer = await screen.findByRole("dialog", { name: "Create Payment Batch" });
    await user.type(within(drawer).getByLabelText(/Batch Name/), "First half");
    await user.click(within(drawer).getByRole("button", { name: "Next" }));
    const people = await screen.findByRole("dialog", { name: "Choose who is paid in this batch" });
    expect(within(people).getByRole("button", { name: "Create batch (0)" })).toBeDisabled();
    await user.click(within(people).getByRole("checkbox", { name: /Asha Rao/ }));
    await user.click(within(people).getByRole("button", { name: "Create batch (1)" }));
    expect(create).toHaveBeenCalledWith("r1", {
      name: "First half",
      description: null,
      employee_ids: ["e1"],
    });
  });

  it("lists batches with their status, and Mark as Paid asks first", async () => {
    vi.spyOn(batchApi, "listPaymentBatches").mockResolvedValue([BATCH, { ...BATCH, id: "b2", name: "Rest", status: "paid" }]);
    const paid = vi.spyOn(batchApi, "markPaymentBatchPaid").mockResolvedValue({ ...BATCH, status: "paid" });
    const user = userEvent.setup();
    renderIt();
    const list = await screen.findByRole("list", { name: "Payment batches" });
    expect(within(list).getByText("NOT PAID")).toBeInTheDocument();
    expect(within(list).getByText("PAID")).toBeInTheDocument();
    expect(await screen.findByRole("rowheader", { name: "ICICI Bank" })).toBeInTheDocument();
    expect(screen.getByText("XXXX7777")).toBeInTheDocument();
    expect(screen.queryByText(/555566667777/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Mark as Paid" }));
    expect(paid).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog", { name: "Mark as Paid" });
    expect(dialog).toHaveTextContent("can no longer be unlocked");
    await user.click(within(dialog).getByRole("button", { name: "Mark as Paid" }));
    await waitFor(() => expect(paid).toHaveBeenCalledWith("r1", "b1"));
  });

  it("someone who may only view sees no create, pay, edit or delete controls", async () => {
    vi.spyOn(batchApi, "listPaymentBatches").mockResolvedValue([BATCH]);
    renderIt(false);
    await screen.findByRole("list", { name: "Payment batches" });
    expect(screen.queryByRole("button", { name: "Create Payment Batch" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as Paid" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Excel" })).toBeInTheDocument();
  });
});

/* Dedupe branch: the payout account setup moved here from the old single-screen pay run,
   where a "Setup Payout" banner was the only place to set it. */
describe("company payout account (moved from the old pay run page)", () => {
  function grantConfigure() {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u1",
        role: "hr_admin",
        company_id: "c",
        grants: defaultGrants("hr_admin"),
        locale: { currency: "INR", number_locale: "en-IN", branch_code_label: "IFSC" },
      } as unknown as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
  }

  it("shows the saved account masked, and saves the same fields through the same call as before", async () => {
    grantConfigure();
    const save = vi.spyOn(payrollApi, "updateStatutoryConfig").mockResolvedValue({} as payrollApi.StatutoryConfig);
    renderIt();
    expect(await screen.findByText("HDFC Bank · ********7777")).toHaveAttribute("data-testid", "payout-account");
    await userEvent.click(screen.getByRole("button", { name: "Change payout account" }));
    expect(screen.getByLabelText("Bank")).toHaveValue("HDFC Bank");
    expect(screen.getByLabelText("Account number")).toHaveValue("********7777");
    await userEvent.clear(screen.getByLabelText("IFSC"));
    await userEvent.type(screen.getByLabelText("IFSC"), "hdfc0009999");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith({
        payout_bank_name: "HDFC Bank",
        payout_account_number: "********7777",
        payout_ifsc_code: "HDFC0009999",
        payout_enabled: true,
      }),
    );
  });

  it("with no account yet it says so and offers to set one up", async () => {
    grantConfigure();
    vi.spyOn(payrollApi, "getStatutoryConfig").mockResolvedValue({} as payrollApi.StatutoryConfig);
    renderIt();
    expect(await screen.findByText("No payout account set up yet.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set up payout account" })).toBeInTheDocument();
  });

  it("without configure on payroll.statutory_config the account is shown with no change control", async () => {
    renderIt();
    expect(await screen.findByText("HDFC Bank · ********7777")).toHaveAttribute("data-testid", "payout-account");
    expect(screen.queryByRole("button", { name: /payout account/ })).not.toBeInTheDocument();
  });
});
