import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollInputsPage } from "../pages/PayrollInputsPage";
import * as payroll from "../api";
import * as hr from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 5: the validation log tab of the payroll inputs page. Only the network is mocked. */

const OPERATE = { level: "operate", scope: "company", mode: "allow" } as const;

function signIn() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-hr",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c",
      grants: { "payroll.runs": OPERATE },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function finding(i: number, extra: Partial<payroll.PayrollValidation> = {}): payroll.PayrollValidation {
  return {
    id: `v${i}`,
    period_year: 2026,
    period_month: 11,
    run_type: "regular",
    run_id: null,
    severity: "error",
    code: "missing_salary",
    message: `Employee ACME-${String(i).padStart(4, "0")} (Person ${i}) has no salary structure assigned, so gross cannot be computed.`,
    employee_id: `e${i}`,
    entity_type: "employee",
    entity_id: `e${i}`,
    is_overridable: false,
    overridden_by: null,
    overridden_at: null,
    override_reason: null,
    ...extra,
  };
}

function log(findings: payroll.PayrollValidation[], canRun: boolean): payroll.PayrollValidationLog {
  return { month: 11, year: 2026, run_type: "regular", can_run: canRun, findings };
}

async function openTab() {
  const user = userEvent.setup();
  render(
    <MemoryRouter>
      <PayrollInputsPage />
    </MemoryRouter>,
  );
  await user.click(await screen.findByRole("tab", { name: "Validation log" }));
  return user;
}

describe("Package 5: payroll validation log", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn();
    vi.spyOn(hr, "listEmployees").mockResolvedValue({ items: [], total: 0, page: 1, limit: 200, pages: 0 } as unknown as Awaited<ReturnType<typeof hr.listEmployees>>);
    vi.spyOn(payroll, "getPayrollReadiness").mockResolvedValue({ month: 11, year: 2026, ready: false, checks: [] });
  });

  it("1: with one open error, the way on to the run is absent", async () => {
    vi.spyOn(payroll, "getPayrollValidationLog").mockResolvedValue(log([finding(1)], false));
    await openTab();
    expect(await screen.findByText(/ACME-0001/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Continue to the pay run" })).not.toBeInTheDocument();
  });

  it("2: twelve errors are all listed, each with a link to its record", async () => {
    const twelve = Array.from({ length: 12 }, (_, i) => finding(i + 1));
    vi.spyOn(payroll, "getPayrollValidationLog").mockResolvedValue(log(twelve, false));
    await openTab();
    const list = await screen.findByRole("list", { name: "Errors" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(12);
    expect(within(list).getAllByRole("link", { name: "Open the record" })[0]).toHaveAttribute("href", "/employees/e1");
  });

  it("an overridable error is overridden with a reason and stays listed, marked", async () => {
    const open = finding(1, { code: "missing_bank_details", is_overridable: true, message: "Employee ACME-0001 (Person 1) has no active bank account, so the salary cannot be paid into one." });
    const done = { ...open, overridden_by: "u-hr", overridden_at: "2026-12-19T10:00:00Z", override_reason: "Paid by cheque" };
    const get = vi.spyOn(payroll, "getPayrollValidationLog");
    get.mockResolvedValueOnce(log([open], false)).mockResolvedValueOnce(log([done], true));
    const send = vi.spyOn(payroll, "overridePayrollValidation").mockResolvedValue(done);
    const user = await openTab();

    await user.type(await screen.findByLabelText(/Reason to override/), "Paid by cheque");
    await user.click(screen.getByRole("button", { name: "Override" }));

    expect(send).toHaveBeenCalledWith("v1", "Paid by cheque");
    expect(await screen.findByText(/Overridden on .*: Paid by cheque/)).toBeInTheDocument();
    expect(screen.getByText(/no active bank account/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Override" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue to the pay run" })).toHaveAttribute("href", "/payroll/run");
  });

  it("a non-overridable error offers no override", async () => {
    vi.spyOn(payroll, "getPayrollValidationLog").mockResolvedValue(log([finding(1)], false));
    await openTab();
    await screen.findByText(/ACME-0001/);
    expect(screen.queryByRole("button", { name: "Override" })).not.toBeInTheDocument();
  });
});
