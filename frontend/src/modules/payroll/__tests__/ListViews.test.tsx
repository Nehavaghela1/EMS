import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ToastProvider } from "../../../app/toast-context";
import * as AuthContextModule from "../../../app/auth-context";
import * as savedViews from "../../../shared/api/savedViews";
import * as payroll from "../api";
import * as runPayslips from "../api/runPayslips";
import * as paymentBatches from "../api/paymentBatches";
import * as hr from "../../hr/api";
import * as identity from "../../identity/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { INDIA_LOCALE } from "../../../test-utils/locale";
import { RaisesPage } from "../pages/RaisesPage";
import { ReimbursementsPage } from "../pages/ReimbursementsPage";
import { PayrollInputsPage } from "../pages/PayrollInputsPage";
import { PayrollRunPage } from "../pages/PayrollRunPage";
import { ManagePayslips } from "../components/ManagePayslips";
import { ManagePayments } from "../components/ManagePayments";
import { RunPaymentRecords } from "../components/RunPaymentRecords";

/** Package 20: every payroll list draws the shared list header, and a person's own
 * default saved view decides which columns show. Only the network calls are mocked. */

function view(entity: savedViews.SavedViewEntity, columns: string[]): savedViews.SavedView {
  return {
    id: `v-${entity}`,
    entity,
    name: "Mine",
    is_default: true,
    is_company_default: false,
    visibility: "private",
    columns,
    criteria: [],
    layout: { widths: {}, frozen: 0, density: "comfortable" },
    shares: [],
    created_by: "u-hr",
    is_mine: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  };
}

/** GET /saved-views answers with this one view for its entity, nothing for the others. */
function serveView(v: savedViews.SavedView | null) {
  vi.spyOn(savedViews, "listSavedViews").mockImplementation(async (entity) => (v && v.entity === entity ? [v] : []));
}

function renderWith(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <ToastProvider>{ui}</ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** The named column headers; a row's action column (pinned, never hidden by a view)
 * has no name. */
function headersOf(table: HTMLElement): string[] {
  return within(table)
    .getAllByRole("columnheader")
    .map((h) => (h.textContent ?? "").trim())
    .filter((name) => name !== "");
}

const EMPLOYEE = { id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "E001" } as hr.Employee;

const RUN: payroll.PayrollRun = {
  id: "run-1",
  company_id: "c",
  month: 10,
  year: 2026,
  status: "approved",
  run_type: "regular",
  idempotency_key: "k",
  total_employees: 1,
  total_gross: "50000.00",
  total_deductions: "5000.00",
  total_net: "45000.00",
  total_employer_cost: "55000.00",
  approved_by: null,
  approved_at: "2026-10-31T00:00:00Z",
  created_at: "2026-10-01T00:00:00Z",
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-hr",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c",
      grants: defaultGrants("hr_admin"),
      locale: INDIA_LOCALE,
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(hr, "listEmployees").mockResolvedValue({
    items: [EMPLOYEE],
    total: 1,
    page: 1,
    limit: 100,
    pages: 1,
    has_next: false,
  } as unknown as Awaited<ReturnType<typeof hr.listEmployees>>);
});

describe("Raises list", () => {
  beforeEach(() => {
    vi.spyOn(payroll, "listRaises").mockResolvedValue([
      {
        id: "r1",
        employee_id: "e1",
        employee_name: "Asha Rao",
        employee_code: "E001",
        summary_id: null,
        increment_percent: "10.00",
        current_ctc: "600000.00",
        proposed_ctc: "660000.00",
        effective_from: "2027-01-01",
        reason: "Annual",
        status: "pending",
        proposed_by: "u-hr",
        created_at: "2026-12-11T00:00:00Z",
        decided_at: null,
        salary_id: null,
      },
    ]);
  });

  it("draws the shared list header", async () => {
    serveView(null);
    renderWith(<RaisesPage />);
    const region = await screen.findByRole("region", { name: "Raises" });
    expect(within(region).getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    serveView(view("raises", ["employee", "status"]));
    renderWith(<RaisesPage />);
    const region = await screen.findByRole("region", { name: "Raises" });
    expect(await within(region).findByText("Waiting for approval")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(within(region).getByRole("table"))).toEqual(["Employee", "Status"]));
  });
});

describe("Reimbursements list", () => {
  beforeEach(() => {
    vi.spyOn(payroll, "listReimbursements").mockResolvedValue({
      items: [
        {
          id: "c1",
          employee_id: "e1",
          type: "travel",
          amount: "2500.00",
          expense_date: "2026-11-10",
          description: "Taxi fare",
          file_object_id: "f1",
          status: "pending",
          approved_by: null,
          approved_at: null,
          rejection_reason: null,
          added_to_payroll_run_id: null,
          created_at: "2026-11-10T10:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });
  });

  it("draws the shared list header", async () => {
    serveView(null);
    renderWith(<ReimbursementsPage />);
    expect(await screen.findByText("Taxi fare")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    serveView(view("reimbursements", ["date", "amount"]));
    renderWith(<ReimbursementsPage />);
    // Reviewers keep the row's Review column: "actions" is pinned and never hidden by a view.
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Date", "Amount", "Actions"]));
    expect(screen.queryByText("Taxi fare")).not.toBeInTheDocument();
  });
});

describe("Payroll inputs: one-off pay and holds", () => {
  beforeEach(() => {
    vi.spyOn(payroll, "getPayrollReadiness").mockResolvedValue({ month: 11, year: 2026, ready: true, checks: [] });
    vi.spyOn(payroll, "listAdjustments").mockResolvedValue([
      {
        id: "a1",
        employee_id: "e1",
        month: "2026-11-01",
        kind: "earning",
        category: "bonus",
        label: "Diwali bonus",
        amount: "5000.00",
        taxable: true,
        status: "pending",
        payroll_run_id: null,
        days: null,
      },
    ]);
    vi.spyOn(payroll, "listHolds").mockResolvedValue([
      { id: "h1", employee_id: "e1", month: "2026-11-01", reason: "Clearance pending", released_at: null },
    ]);
  });

  it("one-off pay draws the shared header and my view's columns", async () => {
    const user = userEvent.setup();
    serveView(view("payroll_adjustments", ["employee", "amount"]));
    renderWith(<PayrollInputsPage />);
    await user.click(await screen.findByRole("tab", { name: "One-off pay" }));
    expect(await screen.findByText("5000.00")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Employee", "Amount"]));
  });

  it("holds draw the shared header and my view's columns", async () => {
    const user = userEvent.setup();
    serveView(view("payroll_holds", ["employee", "reason"]));
    renderWith(<PayrollInputsPage />);
    await user.click(await screen.findByRole("tab", { name: "Holds" }));
    expect(await screen.findByText("Clearance pending")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Employee", "Reason"]));
  });
});

describe("Pay run history", () => {
  beforeEach(() => {
    vi.spyOn(payroll, "listPayrollRuns").mockResolvedValue({ items: [RUN], total: 1, page: 1, limit: 20, pages: 1, has_next: false });
    vi.spyOn(identity, "getMyCompany").mockResolvedValue({ id: "c", name: "Acme" } as unknown as identity.CompanyResponse);
  });

  it("draws the shared list header", async () => {
    serveView(null);
    renderWith(<PayrollRunPage />);
    const history = await screen.findByRole("region", { name: "Pay run history" });
    expect(await within(history).findByText("01/10/2026 - 31/10/2026")).toBeInTheDocument();
    expect(within(history).getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    serveView(view("payroll_runs", ["details", "status"]));
    renderWith(<PayrollRunPage />);
    const history = await screen.findByRole("region", { name: "Pay run history" });
    await within(history).findByText("01/10/2026 - 31/10/2026");
    await vi.waitFor(() => expect(headersOf(within(history).getByRole("table"))).toEqual(["Details", "Payroll status"]));
  });
});

describe("Run payslips", () => {
  beforeEach(() => {
    vi.spyOn(runPayslips, "listRunPayslips").mockResolvedValue([
      {
        employee_id: "e1",
        payroll_item_id: "i1",
        employee_code: "E001",
        name: "Asha Rao",
        department: "Engineering",
        location: "Pune",
        year: 2026,
        month: 11,
        active: true,
        released: true,
        held: false,
        email_sent: false,
      },
    ]);
    vi.spyOn(runPayslips, "listPayslipChannels").mockResolvedValue([]);
    vi.spyOn(hr, "listDepartments").mockResolvedValue({ items: [], total: 0, page: 1, pages: 1, limit: 100 } as unknown as Awaited<
      ReturnType<typeof hr.listDepartments>
    >);
    vi.spyOn(identity, "listLocations").mockResolvedValue([]);
  });

  it("draws the shared list header and my view's columns", async () => {
    serveView(view("payslips", ["code", "rel"]));
    renderWith(<ManagePayslips runId="r1" periodLabel="NOV 2026" canOperate={false} />);
    await screen.findByText("E001");
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Employee Number", "Payslip Released"]));
  });
});

describe("Payment batch employees", () => {
  beforeEach(() => {
    vi.spyOn(paymentBatches, "fetchPendingPayments").mockResolvedValue({ amount: "0.00", employees: 0, lines: [] });
    const batch: paymentBatches.PaymentBatchDetail = {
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
    vi.spyOn(paymentBatches, "listPaymentBatches").mockResolvedValue([batch]);
    vi.spyOn(paymentBatches, "fetchPaymentBatch").mockResolvedValue(batch);
  });

  it("draws the shared list header and my view's columns", async () => {
    const user = userEvent.setup();
    serveView(view("payments", ["name", "amount"]));
    renderWith(<ManagePayments runId="r1" periodLabel="Nov-2026" canOperate={false} />);
    await user.click(await screen.findByRole("tab", { name: "Employees" }));
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Name", "Amount"]));
  });
});

describe("Run payment records", () => {
  beforeEach(() => {
    vi.spyOn(payroll, "getPayrollRunPayments").mockResolvedValue([
      { id: "p1", employee_id: "e1", employee_name: "Asha Rao", employee_code: "E001", amount: "45000.50", status: "paid", bank_reference: "UTR123", paid_on: "2026-12-05" },
    ]);
  });

  it("draws the shared list header and my view's columns", async () => {
    serveView(view("payment_records", ["emp", "status"]));
    renderWith(<RunPaymentRecords runId="r1" />);
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await vi.waitFor(() => expect(headersOf(screen.getByRole("table"))).toEqual(["Employee", "Payment Status"]));
  });
});
