import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RunPaymentRecords } from "../components/RunPaymentRecords";
import * as payrollApi from "../api";
import * as AuthContextModule from "../../../app/auth-context";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";

function renderIt() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <RunPaymentRecords runId="r1" />
    </QueryClientProvider>,
  );
}

/* Dedupe branch: the read-only payment lines moved here from the old pay run page's
   "Payment Records" tab. Only the network layer is mocked; every figure is the server's. */

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", role: "hr_admin", company_id: "c", locale: { currency: "INR", number_locale: "en-IN" } } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
});

describe("run payment records", () => {
  it("lists each payment line with the server's amount, status, reference and date", async () => {
    const get = vi.spyOn(payrollApi, "getPayrollRunPayments").mockResolvedValue([
      { id: "p1", employee_id: "e1", employee_name: "Asha Rao", employee_code: "E001", amount: "45000.50", status: "paid", bank_reference: "UTR123", paid_on: "2026-12-05" },
      { id: "p2", employee_id: "e2", employee_name: "Vikram Shah", employee_code: "E002", amount: "46000.00", status: "pending", bank_reference: null, paid_on: null },
    ]);
    renderIt();
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("r1");
    expect(screen.getByText("Payment records (2)")).toBeInTheDocument();
    expect(screen.getByText("UTR123")).toBeInTheDocument();
    expect(screen.getByText("2026-12-05")).toBeInTheDocument();
    expect(screen.getByText(/45,000\.50/)).toBeInTheDocument();
    expect(screen.getByText("pending")).toBeInTheDocument();
  });

  it("a run with no payment lines (or a refusal) shows the empty state", async () => {
    vi.spyOn(payrollApi, "getPayrollRunPayments").mockRejectedValue(new Error("409"));
    renderIt();
    expect(await screen.findByText("No payment records found")).toBeInTheDocument();
  });
});
