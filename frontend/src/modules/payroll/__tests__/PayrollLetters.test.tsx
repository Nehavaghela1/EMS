import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import * as payrollApi from "../api";
import * as identityApi from "../../identity/api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import { INDIA_LOCALE } from "../../../test-utils/locale";
import { PayrollDocumentsPage } from "../pages/PayrollDocumentsPage";
import { MyPayslipPage } from "../pages/MyPayslipPage";
import { EmployeePayrollLettersCard, FinalSettlementDownloadButton } from "../components/PayrollLetters";
import { ToastProvider } from "../../../app/toast-context";

vi.mock("../api");
vi.mock("../../identity/api");
vi.mock("../../hr/api");

const employee: AuthContextModule.CurrentUser = {
  locale: INDIA_LOCALE,
  id: "u-emp",
  email: "asha@acme.test",
  role: "employee",
  company_id: "c1",
  is_active: true,
  must_change_password: false,
  employee: { id: "e1", employee_code: "ACME-1", first_name: "Asha", last_name: "Rao", department_id: null, position: "Engineer" },
  permissions: [],
  // An employee's self-service payroll grants (own scope).
  grants: {
    "payroll.payslips": { level: "view", scope: "own", mode: "allow" },
    "payroll.statements": { level: "view", scope: "own", mode: "allow" },
    "payroll.bank_accounts": { level: "operate", scope: "own", mode: "allow" },
  },
} as unknown as AuthContextModule.CurrentUser;

function portal(documents: string[], extra: Partial<payrollApi.PayrollPortal> = {}): payrollApi.PayrollPortal {
  return { banner_message: null, contact_name: null, contact_email: null, documents, ...extra };
}

function refusal(message: string, status = 403): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("refused", "ERR_BAD_REQUEST", undefined, undefined, {
    status,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "forbidden", message, details: null, request_id: "r1" } },
  });
}

const PDF = new Blob(["%PDF"], { type: "application/pdf" });

describe("Payroll letters for employees and HR", () => {
  let click: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: employee,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(payrollApi.listMyPayslips).mockResolvedValue([]);
    vi.mocked(identityApi.getMyCompany).mockResolvedValue({ id: "c1", name: "Acme" } as identityApi.CompanyResponse);
    vi.mocked(hrApi.getFnFSettlement).mockResolvedValue(null as unknown as hrApi.FnFSettlement);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  it("My documents shows letter folders only for the letters the company allows", async () => {
    vi.mocked(payrollApi.getPayrollPortal).mockResolvedValue(portal(["salary_certificate", "revision_letter"]));
    render(
      <MemoryRouter>
        <PayrollDocumentsPage />
      </MemoryRouter>,
    );
    expect((await screen.findAllByText("Salary Revision")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Bonus Letters")).toBeNull();
  });

  it("an employee opens Salary Revision, sees each revision and downloads its letter", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getPayrollPortal).mockResolvedValue(portal(["revision_letter", "bonus_letter"]));
    vi.mocked(payrollApi.listMyRevisions).mockResolvedValue([
      { id: "s2", ctc: "960000.00", effective_from: "2026-04-01", previous_ctc: "840000.00", revision_reason: "Annual" },
    ]);
    vi.mocked(payrollApi.downloadMyRevisionLetter).mockResolvedValue(PDF);
    render(
      <MemoryRouter>
        <PayrollDocumentsPage />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByText("Salary Revision"))[0]);
    const list = await screen.findByRole("list", { name: "salary revision letters" });
    expect(within(list).getByText(/Salary revised to ₹9,60,000\.00 a year/)).toBeInTheDocument();
    expect(within(list).getByText(/from ₹8,40,000\.00/)).toBeInTheDocument();
    await user.click(within(list).getByRole("button", { name: /Download salary revision letter/ }));
    expect(payrollApi.downloadMyRevisionLetter).toHaveBeenCalledWith("s2");
    await waitFor(() => expect(click).toHaveBeenCalled());
  });

  it("the server's refusal of a list shows its own message", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.getPayrollPortal).mockResolvedValue(portal(["bonus_letter"]));
    vi.mocked(payrollApi.listMyBonuses).mockRejectedValue(refusal("Your company does not let employees download this letter."));
    render(
      <MemoryRouter>
        <PayrollDocumentsPage />
      </MemoryRouter>,
    );
    await user.click((await screen.findAllByText("Bonus Letters"))[0]);
    expect(await screen.findByText("Your company does not let employees download this letter.")).toBeInTheDocument();
  });

  it("My payslips shows HR's notice and whom to contact, and hides the certificate when not allowed", async () => {
    vi.mocked(payrollApi.getPayrollPortal).mockResolvedValue(
      portal([], { banner_message: "Payroll closes on the 25th.", contact_name: "Priya", contact_email: "payroll@acme.test" }),
    );
    render(
      <ToastProvider>
        <MemoryRouter>
          <MyPayslipPage />
        </MemoryRouter>
      </ToastProvider>,
    );
    expect(await screen.findByRole("note", { name: "Payroll notice" })).toHaveTextContent("Payroll closes on the 25th.");
    expect(screen.getByRole("link", { name: "payroll@acme.test" })).toHaveAttribute("href", "mailto:payroll@acme.test");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Salary Certificate" })).toBeNull());
  });

  it("My payslips keeps the certificate tab where the company allows it", async () => {
    vi.mocked(payrollApi.getPayrollPortal).mockResolvedValue(portal(["salary_certificate"]));
    render(
      <ToastProvider>
        <MemoryRouter>
          <MyPayslipPage />
        </MemoryRouter>
      </ToastProvider>,
    );
    expect(await screen.findByRole("button", { name: "Salary Certificate" })).toBeInTheDocument();
    expect(screen.queryByRole("note", { name: "Payroll notice" })).toBeNull();
  });

  it("HR downloads an employee's bonus letter from the employee's record", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.listEmployeeRevisions).mockResolvedValue([]);
    vi.mocked(payrollApi.listEmployeeBonuses).mockResolvedValue([
      { id: "adj-1", label: "Diwali bonus", amount: "15000.00", month: "2026-10-01", status: "paid" },
    ]);
    vi.mocked(payrollApi.downloadEmployeeBonusLetter).mockResolvedValue(PDF);
    render(<EmployeePayrollLettersCard employeeId="e9" employeeName="Ravi Kumar" />);
    expect(await screen.findByText("No salary revision letters yet.")).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "bonus letters" });
    expect(within(list).getByText("Diwali bonus")).toBeInTheDocument();
    await user.click(within(list).getByRole("button", { name: /Download bonus letter/ }));
    expect(payrollApi.downloadEmployeeBonusLetter).toHaveBeenCalledWith("e9", "adj-1");
    await waitFor(() => expect(click).toHaveBeenCalled());
  });

  it("HR's final settlement download shows the server's refusal", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.downloadFinalSettlementStatement).mockRejectedValue(
      refusal("This employee has no exit date yet.", 422),
    );
    render(<FinalSettlementDownloadButton employeeId="e9" />);
    await user.click(screen.getByRole("button", { name: "Download statement (PDF)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This employee has no exit date yet.");
    expect(payrollApi.downloadFinalSettlementStatement).toHaveBeenCalledWith("e9");
  });
});
