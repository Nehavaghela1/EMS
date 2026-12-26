import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EmployeeFormPage } from "../pages/EmployeeFormPage";
import * as AuthContextModule from "../../../app/auth-context";
import * as HrApi from "../api";
import * as IdentityApi from "../../identity/api";
import * as PayrollApi from "../../payroll/api";
import * as ToastContextModule from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    listDepartments: vi.fn(),
    createEmployee: vi.fn(),
    updateEmployee: vi.fn(),
    getEmployee: vi.fn(),
    getEmployeeNationality: vi.fn(),
    listNationalityOptions: vi.fn(),
    searchManagers: vi.fn(),
  };
});

vi.mock("../../identity/api", async () => {
  const actual = await vi.importActual<typeof import("../../identity/api")>("../../identity/api");
  return { ...actual, listLocations: vi.fn() };
});

vi.mock("../../payroll/api", async () => {
  const actual = await vi.importActual<typeof import("../../payroll/api")>("../../payroll/api");
  return { ...actual, listStructures: vi.fn(), assignEmployeeSalary: vi.fn() };
});

const hrUser: AuthContextModule.CurrentUser = {
  id: "usr-hr-1",
  email: "hr@company.com",
  role: "hr_admin",
  grants: defaultGrants("hr_admin"),
  company_id: "cmp-1",
  is_active: true,
  must_change_password: false,
  employee: null,
  permissions: [],
};

const SERVER_LIST: HrApi.NationalityOption[] = [
  { code: "IN", name: "India" },
  { code: "PK", name: "Pakistan" },
  { code: "AE", name: "United Arab Emirates" },
];

const existing: HrApi.Employee = {
  id: "emp-1",
  user_id: "usr-emp-1",
  company_id: "cmp-1",
  employee_code: "EMP001",
  first_name: "Alice",
  last_name: "Smith",
  email: "alice@company.com",
  personal_email: null,
  phone: null,
  department_id: "dept-1",
  department_name: "Engineering",
  location_id: null,
  reporting_manager_id: null,
  position: "Software Engineer",
  level: "L1",
  is_active: true,
  invitation_status: "activated",
  hire_date: "2025-01-01",
  probation_end_date: null,
  employment_type: "full_time",
  notice_period_days: 30,
  created_at: "2025-01-01T00:00:00Z",
};

function renderForm(path: string) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: hrUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/employees/new" element={<EmployeeFormPage />} />
          <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
          <Route path="/employees/:id" element={<p>Profile</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const employeeUser: AuthContextModule.CurrentUser = {
  ...hrUser,
  id: "usr-emp-1",
  role: "employee",
  grants: defaultGrants("employee"),
};

/* Package 25, finding 5: HR sets one person's attendance pay mode on the edit form.
   "Company setting" sends null so the person follows Settings again. */
describe("attendance pay mode on the employee form", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(ToastContextModule, "useToast").mockReturnValue({ notify: vi.fn() });
    vi.mocked(HrApi.listNationalityOptions).mockResolvedValue([]);
    vi.mocked(HrApi.getEmployeeNationality).mockResolvedValue({
      employee_id: "emp-1",
      nationality: null,
      nationality_name: null,
    });
    vi.mocked(HrApi.listDepartments).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      limit: 50,
      pages: 0,
      has_next: false,
    });
    vi.mocked(IdentityApi.listLocations).mockResolvedValue([]);
    vi.mocked(PayrollApi.listStructures).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      limit: 50,
      pages: 0,
      has_next: false,
    });
  });

  it("HR picks hourly and only that change is sent", async () => {
    const user = userEvent.setup();
    vi.mocked(HrApi.getEmployee).mockResolvedValue({ ...existing, attendance_pay_mode: null });
    vi.mocked(HrApi.updateEmployee).mockResolvedValue(existing);
    renderForm("/employees/emp-1/edit");
    const select = (await screen.findByLabelText("Pay by attendance")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe(""));
    await user.selectOptions(select, "hourly_prorata");
    await user.click(screen.getByRole("button", { name: /Save changes/i }));
    await waitFor(() => expect(HrApi.updateEmployee).toHaveBeenCalled());
    expect(vi.mocked(HrApi.updateEmployee).mock.calls[0]).toEqual([
      "emp-1",
      { attendance_pay_mode: "hourly_prorata" },
    ]);
  });

  it("going back to the company setting sends null", async () => {
    const user = userEvent.setup();
    vi.mocked(HrApi.getEmployee).mockResolvedValue({ ...existing, attendance_pay_mode: "fixed" });
    vi.mocked(HrApi.updateEmployee).mockResolvedValue(existing);
    renderForm("/employees/emp-1/edit");
    const select = (await screen.findByLabelText("Pay by attendance")) as HTMLSelectElement;
    await waitFor(() => expect(select.value).toBe("fixed"));
    await user.selectOptions(select, "");
    await user.click(screen.getByRole("button", { name: /Save changes/i }));
    await waitFor(() => expect(HrApi.updateEmployee).toHaveBeenCalled());
    expect(vi.mocked(HrApi.updateEmployee).mock.calls[0]).toEqual([
      "emp-1",
      { attendance_pay_mode: null },
    ]);
  });

  it("an employee editing their own record does not see it", async () => {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: employeeUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(HrApi.getEmployee).mockResolvedValue(existing);
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/employees/emp-1/edit"]}>
          <Routes>
            <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole("button", { name: /Save changes/i })).toBeInTheDocument();
    expect(screen.queryByLabelText("Pay by attendance")).not.toBeInTheDocument();
  });
});
