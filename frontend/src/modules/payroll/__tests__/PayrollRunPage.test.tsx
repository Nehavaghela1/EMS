import * as payslipApi from "../api/runPayslips";
import * as batchApi from "../api/paymentBatches";
import * as outcomeApi from "../api/runOutcome";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollRunPage } from "../pages/PayrollRunPage";
import * as payrollApi from "../api";
import * as stepsApi from "../api/payrunSteps";
import userEvent from "@testing-library/user-event";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
// Screens write money from the company locale (work prompt 34): these tests sign in as an Indian company.
import { INDIA_LOCALE } from "../../../test-utils/locale";

vi.mock("../api");
vi.mock("../api/payrunSteps");
vi.mock("../api/runOutcome");
vi.mock("../api/paymentBatches");
vi.mock("../api/runPayslips");
vi.mock("../../hr/api");
vi.mock("../../identity/api");

const mockRuns: payrollApi.PayrollRun[] = [
  {
    id: "run-1",
    company_id: "cmp-1",
    month: 11,
    year: 2026,
    status: "draft",
    run_type: "regular",
    idempotency_key: "key-1",
    total_employees: 2,
    total_gross: "150000.00",
    total_deductions: "18000.00",
    total_net: "132000.00",
    total_employer_cost: "165000.00",
    approved_by: null,
    approved_at: null,
    error_message: null,
    created_at: "2026-11-01T00:00:00Z",
  },
  {
    id: "run-2",
    company_id: "cmp-1",
    month: 10,
    year: 2026,
    status: "approved",
    run_type: "regular",
    idempotency_key: "key-2",
    total_employees: 2,
    total_gross: "150000.00",
    total_deductions: "18000.00",
    total_net: "132000.00",
    total_employer_cost: "165000.00",
    approved_by: "usr-admin",
    approved_at: "2026-11-05T00:00:00Z",
    error_message: null,
    created_at: "2026-10-01T00:00:00Z",
  },
];

const mockEmployees: hrApi.Employee[] = [
  {
    id: "emp-1",
    employee_code: "EMP-001",
    first_name: "Rahul",
    last_name: "Sharma",
    work_email: "rahul@example.com",
    department_id: "dept-1",
    department_name: "Engineering",
    position: "Senior Engineer",
    level: "L2",
    is_active: true,
    joining_date: "2026-01-15",
  } as unknown as hrApi.Employee,
];

const mockRunDetail: payrollApi.PayrollRunDetail = {
  run: mockRuns[0],
  items: [
    {
      id: "item-1",
      payroll_run_id: "run-1",
      employee_id: "emp-1",
      ctc_snapshot: "900000.00",
      gross_salary: "75000.00",
      total_deductions: "9000.00",
      net_salary: "66000.00",
      employer_cost: "82500.00",
      earnings_json: [
        { code: "BASIC", name: "Basic Salary", amount: "37500.00" },
        { code: "HRA", name: "House Rent Allowance", amount: "18750.00" },
        { code: "SPECIAL", name: "Special Allowance", amount: "18750.00" },
      ],
      deductions_json: [
        { code: "EPF", name: "Provident Fund", amount: "1800.00" },
        { code: "PT", name: "Professional Tax", amount: "200.00" },
      ],
      employer_contributions_json: [],
      working_days: "30.0",
      present_days: "30.0",
      absent_days: "0.0",
      half_days: "0.0",
      paid_leave_days: "0.0",
      lop_days: "0.0",
      reimbursement_amount: "0.00",
    },
  ],
};

function renderPage() {
  return render(
    <MemoryRouter>
      <ToastProvider>
        <PayrollRunPage />
      </ToastProvider>
    </MemoryRouter>
  );
}

describe("Sub-feature 5.4: PayrollRunPage Frontend", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      user: {
        id: "user-1",
        company_id: "cmp-1",
        email: "hr@example.com",
        role: "hr_admin",
        grants: defaultGrants("hr_admin"),
        locale: INDIA_LOCALE,
      } as any,
      status: "authenticated",
      login: vi.fn(),
      logout: vi.fn(),
      establishSession: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(payrollApi.listPayrollRuns).mockResolvedValue({
      items: mockRuns,
      total: 2,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });
    vi.mocked(hrApi.listEmployees).mockResolvedValue({
      items: mockEmployees,
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.mocked(identityApi.getMyCompany).mockResolvedValue({
      id: "cmp-1",
      name: "Acme Corp",
      slug: "acme",
      country: "IN",
    } as unknown as identityApi.CompanyResponse);
    vi.mocked(payrollApi.getStatutoryConfig).mockResolvedValue({
      pf_enabled: true,
      pf_employee_rate: "12.0",
      pf_employer_rate: "12.0",
      pf_wage_ceiling: "15000",
      pf_restrict_to_ceiling: true,
      esi_enabled: false,
      esi_employee_rate: "0.75",
      esi_employer_rate: "3.25",
      esi_wage_ceiling: "21000",
      pt_enabled: true,
      pt_state: "Gujarat",
      lwf_enabled: false,
      lwf_employee_amount: "0",
      lwf_months: [],
      tds_enabled: true,
      default_tax_regime: "new",
      payout_bank_name: "ICICI Bank Corporate",
      payout_account_number: "9876543210",
      payout_ifsc_code: "ICIC0000412",
      payout_enabled: true,
    });
    vi.mocked(payrollApi.getPayrollRunPayments).mockResolvedValue([]);
    vi.mocked(batchApi.fetchPendingPayments).mockResolvedValue({ amount: "0.00", employees: 0, lines: [] });
    vi.mocked(batchApi.listPaymentBatches).mockResolvedValue([]);
    vi.mocked(payslipApi.listRunPayslips).mockResolvedValue([]);
    vi.mocked(payslipApi.listPayslipChannels).mockResolvedValue([]);
    vi.mocked(hrApi.listDepartments).mockResolvedValue({ items: [], total: 0, page: 1, pages: 0, limit: 100 } as unknown as Awaited<ReturnType<typeof hrApi.listDepartments>>);
    vi.mocked(identityApi.listLocations).mockResolvedValue([]);
    vi.mocked(outcomeApi.fetchRunOutcome).mockResolvedValue({
      run_id: "r",
      year: 2026,
      month: 11,
      payables: {
        bank_transfer: "0.00",
        bank_transfer_employees: 0,
        left_out_employees: 0,
        left_out_amount: "0.00",
        total: "0.00",
      },
      tax: null,
      contributions: [],
    });
  });

  it("5.4 F1: loads and displays active and past payroll runs", async () => {
    renderPage();

    await waitFor(() => {
      expect(payrollApi.listPayrollRuns).toHaveBeenCalled();
    });

    expect(screen.getByText("Run Payroll")).toBeInTheDocument();
    expect(screen.getByText("Payroll History")).toBeInTheDocument();
  });

  it("5.4 F2: switches to Payroll History tab and initiates a new payroll run modal", async () => {
    vi.mocked(payrollApi.createPayrollRun).mockResolvedValue(mockRuns[0]);

    renderPage();

    await waitFor(() => {
      expect(screen.getByText("Payroll History")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Payroll History"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /\+ Create Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /\+ Create Pay Run/i }));

    expect(screen.getByText("Initiate Payroll Run")).toBeInTheDocument();

    const submitBtn = screen.getByRole("button", { name: /^Run$/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(payrollApi.createPayrollRun).toHaveBeenCalled();
    });
  });

  it("5.4 F3: opens run detail view, displays itemized employee breakdown, and approves run", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(payrollApi.approvePayrollRun).mockResolvedValue({
      ...mockRuns[0],
      status: "approved",
      approved_by: "usr-admin",
      approved_at: "2026-11-17T00:00:00Z",
    });

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(payrollApi.getPayrollRunDetail).toHaveBeenCalledWith("run-1");
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    // Check approve button is present for draft run
    const approveBtn = screen.getByRole("button", { name: /Approve & Record Payment/i });
    expect(approveBtn).toBeInTheDocument();

    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(payrollApi.approvePayrollRun).toHaveBeenCalledWith("run-1");
    });
  });

  it("5.4 F4: opens payslip modal from run items and displays payslip breakdown", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    const viewPayslipBtn = screen.getAllByRole("button", { name: /^View$/i })[0];
    fireEvent.click(viewPayslipBtn);

    await waitFor(() => {
      expect(screen.getByText(/Basic Salary/i)).toBeInTheDocument();
      expect(screen.getByText(/House Rent Allowance/i)).toBeInTheDocument();
    });
  });

  it("5.4 F5: deletes/cancels a draft payroll run", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(payrollApi.deletePayrollRun).mockResolvedValue();

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    // Open 3-dot or more options menu
    const moreActionsBtn = screen.getByTitle("More Options / Actions");
    fireEvent.click(moreActionsBtn);

    const deleteBtn = screen.getByRole("button", { name: /Cancel \/ Delete Draft Run/i });
    fireEvent.click(deleteBtn);

    // Confirm dialog
    await waitFor(() => {
      expect(screen.getByText(/Cancel Draft Payroll Run\?/i)).toBeInTheDocument();
    });

    const confirmBtn = screen.getByRole("button", { name: /Cancel Run/i });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(payrollApi.deletePayrollRun).toHaveBeenCalledWith("run-1");
    });
  });

  it("F4: hero renders the exact sum of item net_salary values", async () => {
    // 2 items: 66,000.00 and 44,000.00 -> total net must be 1,10,000.00
    const fixtureDetail: payrollApi.PayrollRunDetail = {
      run: {
        ...mockRuns[0],
        total_net: "999999.00", // deliberate run mismatch to prove hero renders sum of item net_salaries
        total_gross: "150000.00",
        total_deductions: "40000.00",
      },
      items: [
        {
          ...mockRunDetail.items[0],
          id: "item-1",
          net_salary: "66000.00",
        },
        {
          ...mockRunDetail.items[0],
          id: "item-2",
          employee_id: "emp-2",
          net_salary: "44000.00",
        },
      ],
    };
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(fixtureDetail);

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    // 66,000 + 44,000 = 1,10,000.00
    // In Indian locale formatting: ₹1,10,000.00
    expect(screen.getByText("₹1,10,000.00")).toBeInTheDocument();
    expect(screen.queryByText("₹9,99,999.00")).not.toBeInTheDocument();
  });

  it("G5: does not render dummy toast controls and kept action buttons make expected network calls", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(payrollApi.downloadPaymentFile).mockResolvedValue();

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    // Dummy controls must not exist:
    // 1. Comments feature button
    expect(screen.queryByTitle("Add Comments / Notes")).not.toBeInTheDocument();
    // 2. Send Payslip button
    expect(screen.queryByRole("button", { name: /Send Payslip/i })).not.toBeInTheDocument();
    // 3. Filter button in summary table
    expect(screen.queryByTitle("Filter employees")).not.toBeInTheDocument();
    // 4. Duplicate Export Data button in summary table
    expect(screen.queryByRole("button", { name: /Export Data ▾/i })).not.toBeInTheDocument();
    // 5. TDS View link
    expect(screen.queryByRole("button", { name: /The TDS worksheet download/i })).not.toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();

    // Kept action: Download Bank Advice button makes real network call
    const bankAdviceBtn = screen.getByRole("button", { name: /Download Bank Advice/i });
    fireEvent.click(bankAdviceBtn);

    await waitFor(() => {
      expect(payrollApi.downloadPaymentFile).toHaveBeenCalledWith("run-1");
    });
  });

  it("I4: generated CSV first data row contains employee code and name, and no UUID", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);

    // Spy on createElement & appendChild to inspect CSV content
    let downloadedContent = "";
    const originalCreateElement = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation((tagName: string) => {
      const element = originalCreateElement(tagName);
      if (tagName.toLowerCase() === "a") {
        const origSetAttribute = element.setAttribute.bind(element);
        element.setAttribute = (name: string, value: string) => {
          if (name === "href" && value.startsWith("data:text/csv")) {
            downloadedContent = decodeURI(value.replace("data:text/csv;charset=utf-8,", ""));
          }
          return origSetAttribute(name, value);
        };
      }
      return element;
    });

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByText("Rahul Sharma")).toBeInTheDocument();
    });

    // Open options menu and trigger CSV export
    const moreActionsBtn = screen.getByTitle("More Options / Actions");
    fireEvent.click(moreActionsBtn);

    const exportBtn = screen.getByRole("button", { name: /Export Payroll Summary \(CSV\)/i });
    fireEvent.click(exportBtn);

    expect(downloadedContent).toBeTruthy();
    const [headerLine, firstDataLine] = downloadedContent.split("\n");
    expect(headerLine).toBe("Employee Code,Employee Name,CTC Snapshot,Gross Salary,Deductions,Net Salary");
    // emp-1 has employee_code EMP-001, name "Rahul Sharma", and ctc 900000.00
    expect(firstDataLine).toBe('EMP-001,"Rahul Sharma",900000.00,75000.00,9000.00,66000.00');
    // Ensure no UUID in data line
    expect(firstDataLine).not.toContain("emp-1");
    expect(firstDataLine).not.toMatch(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i);
  });

  it("B7/B6: Send Payslip dialog sends only the ticked employees and renders skipped reasons", async () => {
    // Provide a paid run
    const paidRun: payrollApi.PayrollRun = {
      ...mockRuns[1],
      id: "run-paid-1",
      status: "paid",
    };
    const empWithEmail: hrApi.Employee = {
      id: "emp-1",
      employee_code: "EMP-001",
      first_name: "Rahul",
      last_name: "Sharma",
      email: "rahul@example.com",
    } as unknown as hrApi.Employee;

    const empNoEmail: hrApi.Employee = {
      id: "emp-2",
      employee_code: "EMP-002",
      first_name: "Pooja",
      last_name: "Patel",
      email: "",
    } as unknown as hrApi.Employee;

    vi.mocked(payrollApi.listPayrollRuns).mockResolvedValue({
      items: [paidRun],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });
    vi.mocked(hrApi.listEmployees).mockResolvedValue({
      items: [empWithEmail, empNoEmail],
      total: 2,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });

    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue({
      run: paidRun,
      items: [
        {
          id: "item-1",
          payroll_run_id: "run-paid-1",
          employee_id: "emp-1",
          gross_salary: "75000.00",
          total_deductions: "9000.00",
          net_salary: "66000.00",
        } as unknown as payrollApi.PayrollItem,
        {
          id: "item-2",
          payroll_run_id: "run-paid-1",
          employee_id: "emp-2",
          gross_salary: "50000.00",
          total_deductions: "5000.00",
          net_salary: "45000.00",
        } as unknown as payrollApi.PayrollItem,
      ],
    });

    const sendMock = vi.mocked(payrollApi.sendPayrollRunPayslips).mockResolvedValue({
      run_id: "run-paid-1",
      delivery: "console",
      total_selected: 1,
      queued_count: 1,
      skipped_count: 0,
      recipients: [
        { employee_id: "emp-1", status: "queued", reason: null },
      ],
    });

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Send Payslip/i })).toBeInTheDocument();
    });

    // Click Send Payslip button to open modal
    fireEvent.click(screen.getByRole("button", { name: /Send Payslip/i }));

    // Verify modal elements
    await waitFor(() => {
      expect(screen.getByText("Send Payslips via Email")).toBeInTheDocument();
    });
    expect(screen.getByText(/Send to 1 of 2 employees/i)).toBeInTheDocument();

    // emp-2 has no email, so should indicate "No email address on file"
    expect(screen.getByText("No email address on file")).toBeInTheDocument();

    // Trigger send
    const submitBtn = screen.getByRole("button", { name: /Send to 1 of 2/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(sendMock).toHaveBeenCalledWith("run-paid-1", ["emp-1"]);
    });

    // Server returned delivery: "console", so verify warning renders
    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeInTheDocument();
      expect(screen.getByText(/The email backend is configured to/i)).toBeInTheDocument();
    });
  });

  it("unlocks attendance with reason for a paid payroll run and handles re-lock", async () => {
    const paidRun: payrollApi.PayrollRun = {
      id: "run-paid-1",
      company_id: "cmp-1",
      month: 10,
      year: 2026,
      status: "paid",
      run_type: "regular",
      idempotency_key: "key-paid-1",
      total_employees: 2,
      total_gross: "150000.00",
      total_deductions: "18000.00",
      total_net: "132000.00",
      total_employer_cost: "165000.00",
      approved_by: "user-1",
      approved_at: "2026-10-31T10:00:00Z",
      error_message: null,
      created_at: "2026-10-01T10:00:00Z",
      is_attendance_unlocked: false,
    };

    vi.mocked(payrollApi.listPayrollRuns).mockResolvedValue({
      items: [paidRun],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });

    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue({
      run: paidRun,
      items: mockRunDetail.items,
    });

    const unlockMock = vi.mocked(payrollApi.unlockPayrollRunAttendance).mockResolvedValue({
      ...paidRun,
      is_attendance_unlocked: true,
      attendance_unlocked_at: "2026-11-24T10:00:00Z",
      attendance_unlock_reason: "Punch correction ticket #8942",
    });

    const relockMock = vi.mocked(payrollApi.relockPayrollRunAttendance).mockResolvedValue({
      ...paidRun,
      is_attendance_unlocked: false,
    });

    renderPage();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /View & Process Pay Run/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /View & Process Pay Run/i }));

    // Verify Attendance Locked banner is displayed
    await waitFor(() => {
      expect(screen.getByText("Attendance Locked")).toBeInTheDocument();
    });

    const unlockBtn = screen.getByRole("button", { name: /Unlock Attendance/i });
    expect(unlockBtn).toBeInTheDocument();

    // Click Unlock Attendance button to open modal
    fireEvent.click(unlockBtn);

    expect(screen.getByText("Unlock Attendance for Correction")).toBeInTheDocument();
    const reasonInput = screen.getByPlaceholderText(/punch clock correction/i);
    fireEvent.change(reasonInput, { target: { value: "Punch correction ticket #8942" } });

    fireEvent.click(screen.getByRole("button", { name: /Confirm Unlock/i }));

    await waitFor(() => {
      expect(unlockMock).toHaveBeenCalledWith("run-paid-1", "Punch correction ticket #8942");
    });

    // Verify UI updates to unlocked state
    await waitFor(() => {
      expect(screen.getByText("Attendance Unlocked")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Re-lock Attendance/i })).toBeInTheDocument();
    });

    // Re-lock flow
    fireEvent.click(screen.getByRole("button", { name: /Re-lock Attendance/i }));
    expect(screen.getByRole("heading", { name: "Re-lock Attendance" })).toBeInTheDocument();
    const relockReasonInput = screen.getByPlaceholderText(/sealing attendance again/i);
    fireEvent.change(relockReasonInput, { target: { value: "Corrections completed, sealing again" } });

    fireEvent.click(screen.getByRole("button", { name: /Confirm Re-lock/i }));

    await waitFor(() => {
      expect(relockMock).toHaveBeenCalledWith("run-paid-1", "Corrections completed, sealing again");
    });
  });

  // Package 8b F1: the six-step shell is the run detail's working area (spec 8.9).
  const STEP_KEYS = [
    "leaves_attendance",
    "new_joinees_exits",
    "bonus_revisions_overtime",
    "reimbursement_adhoc",
    "holds_arrears",
    "statutory_overrides",
  ];
  function stepsResponse(runId: string, done: string[]): stepsApi.RunStepsResponse {
    return {
      run_id: runId,
      statutory_components: ["PT", "EPF", "ESI"],
      steps: STEP_KEYS.map((key) => ({
        step_key: key,
        completed: done.includes(key),
        completed_by: null,
        completed_at: null,
        sub_steps: null,
      })),
    };
  }

  async function openRun() {
    renderPage();
    const view = await screen.findByRole("button", { name: /View & Process Pay Run/i });
    await userEvent.click(view);
    await waitFor(() => expect(payrollApi.getPayrollRunDetail).toHaveBeenCalledWith("run-1"));
  }

  it("8b F1: an open run shows the six steps read from the server", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(
      stepsResponse("run-1", ["leaves_attendance"]),
    );

    await openRun();

    expect(await screen.findByText("Progress: 1 of 6 steps completed")).toBeInTheDocument();
    expect(stepsApi.fetchRunSteps).toHaveBeenCalledWith("run-1");
    expect(screen.getByText("Override (PT, EPF, ESI)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Finalize Payroll" })).toBeDisabled();
  });

  it("8b F1: Finalize is refused while readiness checks fail, and approves once ready", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", STEP_KEYS));
    vi.mocked(payrollApi.getPayrollReadiness).mockResolvedValueOnce({
      month: 11,
      year: 2026,
      ready: false,
      checks: [],
    });
    vi.mocked(payrollApi.approvePayrollRun).mockResolvedValue({
      ...mockRuns[0],
      status: "approved",
    });

    await openRun();
    const finalize = await screen.findByRole("button", { name: "Finalize Payroll" });
    await waitFor(() => expect(finalize).toBeEnabled());

    await userEvent.click(finalize);
    expect(await screen.findByText(/Payroll finalization aborted/i)).toBeInTheDocument();
    expect(payrollApi.approvePayrollRun).not.toHaveBeenCalled();

    vi.mocked(payrollApi.getPayrollReadiness).mockResolvedValueOnce({
      month: 11,
      year: 2026,
      ready: true,
      checks: [],
    });
    await userEvent.click(screen.getByRole("button", { name: "Finalize Payroll" }));
    await waitFor(() => expect(payrollApi.approvePayrollRun).toHaveBeenCalledWith("run-1"));
  });

  it("8b F5: Preview Run Payroll works the run out again, then reloads it", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", []));
    vi.mocked(stepsApi.previewPayrollRun).mockResolvedValue({ id: "run-1", status: "draft" });
    vi.mocked(payrollApi.refreshPayrollValidationLog).mockResolvedValue({
      month: 11,
      year: 2026,
      run_type: "regular",
      can_run: true,
      findings: [],
    });

    await openRun();
    vi.mocked(payrollApi.getPayrollRunDetail).mockClear();
    await userEvent.click(await screen.findByRole("button", { name: "Preview Run Payroll" }));

    await waitFor(() => expect(stepsApi.previewPayrollRun).toHaveBeenCalledWith("run-1"));
    await waitFor(() => expect(payrollApi.getPayrollRunDetail).toHaveBeenCalledWith("run-1"));
    expect(await screen.findByText("Preview refreshed.")).toBeInTheDocument();
  });

  it("8b F6: a step lists its live records and a bonus pay action is saved", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", []));
    vi.mocked(stepsApi.fetchStepRecords).mockResolvedValue({
      run_id: "run-1",
      step_key: "bonus_revisions_overtime",
      sub_steps: {
        bonus: [
          {
            id: "b-1",
            source: "plan",
            employee_id: "emp-1",
            employee_name: "Asha Rao",
            employee_code: "E001",
            payout_date: "2026-11-15",
            bonus_type: "Festival",
            amount: "5000.00",
            pay_action: "pay",
            status: "pending",
            comment: null,
          },
        ],
        salary_revision: [],
        overtime: [],
        shift_allowance: [],
      },
    });
    vi.mocked(stepsApi.applyBonusAction).mockResolvedValue({});

    await openRun();
    await userEvent.click(await screen.findByText("Bonus, Salary Revisions & Overtime"));

    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("Festival")).toBeInTheDocument();
    expect(screen.getByText(/All pending bonuses to be paid/)).toBeInTheDocument();
    expect(stepsApi.fetchStepRecords).toHaveBeenCalledWith("run-1", "bonus_revisions_overtime");

    await userEvent.selectOptions(screen.getByLabelText("Pay action for Asha Rao"), "hold");
    await waitFor(() =>
      expect(stepsApi.applyBonusAction).toHaveBeenCalledWith("b-1", { pay_action: "hold" }),
    );
  });

  it("8b F7: the activity rail lists the run's history and an aborted finalize in red", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", STEP_KEYS));
    vi.mocked(stepsApi.recordFinalizeAborted).mockResolvedValue();
    vi.mocked(stepsApi.fetchRunActivity).mockResolvedValue([
      {
        id: "a-2",
        action: "payroll.run_finalize_aborted",
        label: "Payroll finalization aborted",
        step_key: null,
        actor_name: "Neha Shah",
        at: "2026-12-20T04:00:00Z",
        alert: true,
      },
      {
        id: "a-1",
        action: "payroll.run_step_completed",
        label: "Completed a step",
        step_key: "leaves_attendance",
        actor_name: "Neha Shah",
        at: "2026-12-20T03:00:00Z",
        alert: false,
      },
    ]);
    vi.mocked(payrollApi.getPayrollReadiness).mockResolvedValue({
      month: 11,
      year: 2026,
      ready: false,
      checks: [],
    });

    await openRun();
    const rail = await screen.findByRole("complementary", { name: "Pay run activity" });
    const items = await within(rail).findAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Payroll finalization aborted");
    expect(items[0]).toHaveAttribute("data-alert", "true");
    expect(items[1]).toHaveTextContent("Completed a step: Leaves, Attendance & Daily Wages");
    expect(items[1]).toHaveAttribute("data-alert", "false");

    const finalize = await screen.findByRole("button", { name: "Finalize Payroll" });
    await waitFor(() => expect(finalize).toBeEnabled());
    await userEvent.click(finalize);
    await waitFor(() => expect(stepsApi.recordFinalizeAborted).toHaveBeenCalledWith("run-1"));
  });

  it("8b F1: a finalized run collapses and Unlock sends the reason", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue({
      ...mockRunDetail,
      run: { ...mockRunDetail.run, status: "approved" },
    });
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", STEP_KEYS));
    vi.mocked(stepsApi.unlockPayrollRun).mockResolvedValue({ status: "approved" });

    await openRun();

    expect(await screen.findByText("FINALIZED")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Unlock" }));
    await userEvent.type(screen.getByLabelText("Unlock reason"), "Wrong LOP for two people");
    await userEvent.click(screen.getByRole("button", { name: "Confirm Unlock" }));
    await waitFor(() =>
      expect(stepsApi.unlockPayrollRun).toHaveBeenCalledWith("run-1", "Wrong LOP for two people"),
    );
  });

  it("8b F4: Review all employees shows the net salary review and the compare drawer", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(payrollApi.getPayrollReadiness).mockResolvedValue({
      month: 11,
      year: 2026,
      ready: true,
      checks: [],
    });
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", []));
    vi.mocked(stepsApi.fetchNetSalaryReview).mockResolvedValue([
      {
        employee_id: "emp-1",
        previous_gross: "50000.00",
        previous_payable_days: "28.0",
        previous_lop_days: "2.0",
        current_gross: "55000.00",
        current_payable_days: "30.0",
        current_lop_days: "0.0",
        percent_change: "10.00",
        reasons: ["Loss of pay days", "Yearly Bonus"],
        period_year: 2026,
        period_month: 11,
      },
    ]);
    vi.mocked(stepsApi.fetchEmployeeCompare).mockResolvedValue([
      {
        name: "Yearly Bonus",
        kind: "earning",
        previous_amount: "0.00",
        current_amount: "5000.00",
        change: "5000.00",
        change_percent: "100.00",
      },
    ]);

    await openRun();
    await userEvent.click(await screen.findByRole("button", { name: "Review all employees" }));

    const dialog = await screen.findByRole("dialog", { name: /Review all employees/i });
    expect(stepsApi.fetchNetSalaryReview).toHaveBeenCalledWith("run-1");
    expect(await within(dialog).findByText("Loss of pay days, Yearly Bonus")).toBeInTheDocument();
    expect(within(dialog).getByText("10.00%")).toBeInTheDocument();
    expect(within(dialog).getByText(/OCT-2026/)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole("button", { name: "View Detail" }));
    await waitFor(() =>
      expect(stepsApi.fetchEmployeeCompare).toHaveBeenCalledWith("run-1", "emp-1"),
    );
    const drawer = await screen.findByRole("dialog", { name: /COMPARE — Rahul/ });
    expect(within(drawer).getByText("Yearly Bonus")).toBeInTheDocument();
    expect(within(drawer).getByText("100.00%")).toBeInTheDocument();
  });

  it("8b F4: Unprocessed Salaries lists blocked employees with links that open the fix", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", []));
    vi.mocked(stepsApi.fetchNetSalaryReview).mockResolvedValue([]);
    vi.mocked(payrollApi.getPayrollReadiness).mockResolvedValue({
      month: 11,
      year: 2026,
      ready: false,
      checks: [
        {
          key: "missing_bank_details",
          label: "Bank details missing",
          severity: "block",
          count: 1,
          items: [{ employee_id: "emp-1", employee_name: "Rahul Sharma", detail: "No bank account" }],
        },
        {
          key: "missing_salary",
          label: "No salary assigned",
          severity: "block",
          count: 1,
          items: [{ employee_id: "emp-1", employee_name: "Rahul Sharma", detail: "No salary" }],
        },
        {
          key: "pending_leaves",
          label: "Pending leaves",
          severity: "off",
          count: 1,
          items: [{ employee_id: "emp-2", employee_name: "Pooja", detail: "ignored" }],
        },
      ],
    });

    await openRun();
    await userEvent.click(await screen.findByRole("button", { name: "Review all employees" }));
    const dialog = await screen.findByRole("dialog", { name: /Review all employees/i });
    await userEvent.click(within(dialog).getByRole("button", { name: "Continue" }));

    expect(await within(dialog).findByText("Rahul Sharma")).toBeInTheDocument();
    expect(within(dialog).queryByText("Pooja")).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "2 Warnings" }));
    expect(within(dialog).getByRole("link", { name: "Add bank details" })).toHaveAttribute(
      "href",
      "/employees/emp-1",
    );
    expect(within(dialog).getByRole("link", { name: "Add salary" })).toHaveAttribute(
      "href",
      "/employees/emp-1",
    );
  });

  it("8b F2: the summary band shows the cost equation, last period and the breakdown", async () => {
    vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue(mockRunDetail);
    vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-1", []));
    const period = (over: Partial<stepsApi.RunPeriodFigures>): stepsApi.RunPeriodFigures => ({
      year: 2026,
      month: 11,
      employees: 3,
      joiners: 1,
      leavers: 1,
      calendar_days: 30,
      processed: 2,
      total: 3,
      employee_deposit: "86200.00",
      total_deductions: "3800.00",
      total_contributions: "3600.00",
      total_payroll_cost: "93600.00",
      deduction_lines: [
        { name: "PF", amount: "3600.00" },
        { name: "PT", amount: "200.00" },
      ],
      contribution_lines: [{ name: "Employer PF", amount: "3600.00" }],
      ...over,
    });
    vi.mocked(stepsApi.fetchRunSummary).mockResolvedValue({
      current: period({}),
      previous: period({ month: 10, employees: 1, total_payroll_cost: "41800.00" }),
    });

    await openRun();

    const band = await screen.findByRole("region", { name: "Pay run summary" });
    expect(stepsApi.fetchRunSummary).toHaveBeenCalledWith("run-1");
    expect(within(band).getByText("Calendar Days")).toBeInTheDocument();
    expect(within(band).getByText("2 / 3")).toBeInTheDocument();
    expect(within(band).getByLabelText("Joiners")).toHaveTextContent("1");
    expect(within(band).getByLabelText("Leavers")).toHaveTextContent("1");
    const equation = within(band).getByLabelText("Total Payroll Cost equation");
    expect(equation).toHaveTextContent(
      /Total Payroll Cost.*93,600.*=.*Employee Deposit.*86,200.*\+.*Total Deductions.*3,800.*\+.*Total Contributions.*3,600/,
    );
    const cost = within(band).getByLabelText("Total Payroll Cost last period");
    expect(cost).toHaveTextContent(/41,800/);
    expect(cost).toHaveAttribute("data-trend", "up");
    // P15: previous figures are green when this period went up, red when it went down.
    expect(cost).toHaveClass("text-emerald-600");

    await userEvent.click(within(band).getByRole("button", { name: "Breakdown of Total Deductions" }));
    const list = within(band).getByRole("list", { name: "Total Deductions breakdown" });
    expect(within(list).getByText("PT")).toBeInTheDocument();
    expect(within(list).getByText(/3,600/)).toBeInTheDocument();
  });

  describe("8b F3: pay group selector and month strip", () => {
    beforeEach(() => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-11-15T09:00:00Z"));
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("shows the five states, scoped to the default pay group, and opens a period's run", async () => {
      vi.mocked(identityApi.getMyCompany).mockResolvedValue({
        id: "cmp-1",
        name: "Acme Pvt Ltd",
        created_at: "2026-08-05T00:00:00Z",
      } as unknown as identityApi.CompanyResponse);
      vi.mocked(payrollApi.listPayrollRuns).mockResolvedValue({
        items: [
          mockRuns[0],
          { ...mockRuns[0], id: "run-oct", month: 10, status: "approved" },
        ],
        total: 2,
        page: 1,
        limit: 20,
        pages: 1,
        has_next: false,
      });
      vi.mocked(payrollApi.getPayrollRunDetail).mockResolvedValue({
        ...mockRunDetail,
        run: { ...mockRunDetail.run, id: "run-oct", month: 10, status: "approved" },
      });
      vi.mocked(stepsApi.fetchRunSteps).mockResolvedValue(stepsResponse("run-oct", STEP_KEYS));

      renderPage();

      const selector = await screen.findByRole("combobox", { name: "Pay group" });
      expect(selector).toHaveDisplayValue("Default pay group");
      expect(await screen.findByText("Acme Pvt Ltd")).toBeInTheDocument();

      const strip = screen.getByRole("list", { name: "Pay periods" });
      const state = (label: string) =>
        within(within(strip).getByRole("button", { name: new RegExp(label) })).getByTestId(
          "period-state",
        ).textContent;
      expect(state("JUL 2026")).toBe("NO DATA");
      expect(state("SEP 2026")).toBe("PENDING");
      expect(state("OCT 2026")).toBe("COMPLETED");
      expect(state("NOV 2026")).toBe("CURRENT");
      expect(state("DEC 2026")).toBe("UPCOMING");
      expect(within(strip).getByRole("button", { name: /NOV 2026/ })).toHaveAttribute(
        "aria-current",
        "true",
      );

      await userEvent.click(within(strip).getByRole("button", { name: /OCT 2026/ }));
      await waitFor(() => expect(payrollApi.getPayrollRunDetail).toHaveBeenCalledWith("run-oct"));
    });
  });
});
