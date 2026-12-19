import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EmployeeProfilePage } from "../pages/EmployeeProfilePage";
import * as AuthContextModule from "../../../app/auth-context";
import * as HrApi from "../api";
import * as PayrollApi from "../../payroll/api";
import * as TimeLeaveApi from "../../time_leave/api";
import * as ToastContextModule from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    getEmployee: vi.fn(),
    updateEmployee: vi.fn(),
    deactivateEmployee: vi.fn(),
    reactivateEmployee: vi.fn(),
    resendInvite: vi.fn(),
    updateUserRole: vi.fn(),
  };
});

vi.mock("../../payroll/api", async () => {
  const actual = await vi.importActual<typeof import("../../payroll/api")>("../../payroll/api");
  return {
    ...actual,
    listEmployeePayslips: vi.fn(),
    listStructures: vi.fn(),
    assignEmployeeSalary: vi.fn(),
    getStatutoryConfig: vi.fn(),
    updateStatutoryConfig: vi.fn(),
  };
});

vi.mock("../../time_leave/api", async () => {
  const actual = await vi.importActual<typeof import("../../time_leave/api")>("../../time_leave/api");
  return {
    ...actual,
    getAssignedShift: vi.fn(),
    getLeaveBalance: vi.fn(),
    listHolidays: vi.fn(),
    listLeaveTypes: vi.fn(),
    listLeaves: vi.fn(),
    applyLeave: vi.fn(),
  };
});

describe("Sub-feature 2.3: Profile & Editing Frontend", () => {
  const mockNotify = vi.fn();
  let queryClient: QueryClient;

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

  const selfEmployeeUser: AuthContextModule.CurrentUser = {
    id: "usr-emp-1",
    email: "emp@company.com",
    role: "employee",
    grants: defaultGrants("employee"),
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: {
      id: "emp-1",
      employee_code: "EMP-001",
      first_name: "Alice",
      last_name: "Smith",
      department_id: "dept-1",
      position: "Software Engineer",
    },
    permissions: [],
  };

  const otherEmployeeUser: AuthContextModule.CurrentUser = {
    id: "usr-emp-999",
    email: "other@company.com",
    role: "employee",
    grants: defaultGrants("employee"),
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: {
      id: "emp-999",
      employee_code: "EMP-999",
      first_name: "Stranger",
      last_name: "Person",
      department_id: "dept-1",
      position: "Engineer",
    },
    permissions: [],
  };

  const mockEmployeeData: HrApi.Employee = {
    id: "emp-1",
    user_id: "usr-emp-1",
    company_id: "cmp-1",
    employee_code: "EMP001",
    first_name: "Alice",
    last_name: "Smith",
    email: "alice@company.com",
    personal_email: "alice.personal@gmail.com",
    phone: "9876543210",
    department_id: "dept-1",
    department_name: "Engineering",
    location_id: "loc-1",
    reporting_manager_id: null,
    position: "Software Engineer",
    level: "L1",
    employment_type: "full_time",
    hire_date: "2024-01-01",
    probation_end_date: null,
    notice_period_days: 30,
    is_active: true,
    invitation_status: "activated",
    created_at: "2024-01-01T00:00:00Z",
  };

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    vi.spyOn(ToastContextModule, "useToast").mockReturnValue({
      notify: mockNotify,
    });
    vi.mocked(HrApi.getEmployee).mockResolvedValue(mockEmployeeData);
    vi.mocked(TimeLeaveApi.getAssignedShift).mockResolvedValue(null);
  });

  function renderProfile(user: AuthContextModule.CurrentUser = hrUser) {
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });

    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/employees/emp-1"]}>
          <Routes>
            <Route path="/employees/:id" element={<EmployeeProfilePage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }

  it("Rule 1: renders employee overview with details, code, and active status", async () => {
    renderProfile(hrUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();
    expect(screen.getAllByText("EMP001").length).toBeGreaterThan(0);
    expect(screen.getByText(/● Active/i)).toBeInTheDocument();
    expect(screen.getByText("Basic Information")).toBeInTheDocument();
    expect(screen.getByText("Personal Information")).toBeInTheDocument();
  });

  it("Rule 2: allows employee to edit their own personal information via modal", async () => {
    const user = userEvent.setup();
    vi.mocked(HrApi.updateEmployee).mockResolvedValueOnce({
      ...mockEmployeeData,
      personal_email: "alice.updated@gmail.com",
    });

    renderProfile(selfEmployeeUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();

    // Find and click the edit personal info button
    const editPersonalBtn = screen.getByTitle("Edit Personal Information");
    await user.click(editPersonalBtn);

    expect(await screen.findByRole("heading", { level: 3, name: "Edit Personal Information" })).toBeInTheDocument();

    const personalEmailInput = screen.getByPlaceholderText("e.g. personal@gmail.com");
    await user.clear(personalEmailInput);
    await user.type(personalEmailInput, "alice.updated@gmail.com");

    const saveBtn = screen.getByRole("button", { name: /Save Details/i });
    await user.click(saveBtn);

    await waitFor(() => {
      expect(HrApi.updateEmployee).toHaveBeenCalledWith(
        "emp-1",
        expect.objectContaining({
          personal_email: "alice.updated@gmail.com",
        })
      );
      expect(mockNotify).toHaveBeenCalledWith("Personal details updated successfully.");
    });
  });

  it("Permissions: with profile editing set to view only, the employee sees no edit buttons", async () => {
    renderProfile({
      ...selfEmployeeUser,
      grants: {
        ...defaultGrants("employee"),
        "hr.employee_edit": { level: "view", scope: "own", mode: "custom" },
      },
    });
    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();
    expect(screen.queryByTitle("Edit Personal Information")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Edit Contact Information")).not.toBeInTheDocument();
  });

  it("Rule 3: employee cannot edit protected first_name and work email in Basic Information modal", async () => {
    const user = userEvent.setup();
    renderProfile(selfEmployeeUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();

    const editBasicBtn = screen.getByTitle("Edit Contact Information");
    await user.click(editBasicBtn);

    expect(await screen.findByRole("heading", { level: 3, name: "Edit Basic Information" })).toBeInTheDocument();

    // Work prompt 22 C3: a field the user cannot change is not rendered (was: disabled).
    expect(screen.queryByDisplayValue("Alice")).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue("alice@company.com")).not.toBeInTheDocument();
  });

  it("Rule 4: HR admin can edit basic fields (first_name, position, department) in Basic Information modal", async () => {
    const user = userEvent.setup();
    vi.mocked(HrApi.updateEmployee).mockResolvedValueOnce({
      ...mockEmployeeData,
      first_name: "Alicia",
    });

    renderProfile(hrUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();

    const editBasicBtn = screen.getByTitle("Edit Basic Information");
    await user.click(editBasicBtn);

    expect(await screen.findByRole("heading", { level: 3, name: "Edit Basic Information" })).toBeInTheDocument();

    const firstNameInput = screen.getByDisplayValue("Alice");
    expect(firstNameInput).not.toBeDisabled();

    await user.clear(firstNameInput);
    await user.type(firstNameInput, "Alicia");

    const saveBtn = screen.getByRole("button", { name: /Save Changes/i });
    await user.click(saveBtn);

    await waitFor(() => {
      expect(HrApi.updateEmployee).toHaveBeenCalledWith(
        "emp-1",
        expect.objectContaining({
          first_name: "Alicia",
        })
      );
      expect(mockNotify).toHaveBeenCalledWith("Basic information updated successfully.");
    });
  });

  it("Rule 5: another employee without HR role cannot see edit buttons on someone else's profile", async () => {
    renderProfile(otherEmployeeUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();

    expect(screen.queryByTitle("Edit Basic Information")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Edit Contact Information")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Edit Personal Information")).not.toBeInTheDocument();
  });

  it("PART J: View Details button switches to Leave Requests & History tab showing employee leave history and year filter", async () => {
    const user = userEvent.setup();
    const currentYear = new Date().getFullYear();

    vi.mocked(TimeLeaveApi.listLeaveTypes).mockResolvedValue([
      { id: "lt-vacation", name: "Vacation", days_per_year: "15.0", is_active: true } as any,
    ]);

    vi.mocked(TimeLeaveApi.listLeaves).mockImplementation(async (params) => {
      if (params.date_from?.startsWith(String(currentYear))) {
        return {
          items: [
            {
              id: "leave-rec-1",
              employee_id: "emp-1",
              leave_type_id: "lt-vacation",
              start_date: `${currentYear}-06-10`,
              end_date: `${currentYear}-06-12`,
              total_days: "3.0",
              is_half_day: false,
              reason: "Summer holiday",
              status: "rejected",
              approved_by: "usr-mgr-12345678",
              approved_at: `${currentYear}-06-08T10:00:00Z`,
              rejection_reason: "Critical project deadline",
              created_at: `${currentYear}-06-05T10:00:00Z`,
            } as any,
          ],
          total: 1,
          page: 1,
          limit: 100,
          pages: 1,
          has_next: false,
        };
      }
      return {
        items: [],
        total: 0,
        page: 1,
        limit: 100,
        pages: 0,
        has_next: false,
      };
    });

    renderProfile(hrUser);

    expect(await screen.findByRole("heading", { level: 1, name: /Alice Smith/i })).toBeInTheDocument();

    // Click on the Leave profile tab
    const leaveTab = screen.getByRole("button", { name: "Leave" });
    await user.click(leaveTab);

    // Verify "View Details ›" button is present and not an <a> tag linking to /leaves
    const viewDetailsBtn = screen.getByRole("button", { name: /View Details ›/i });
    expect(viewDetailsBtn).toBeInTheDocument();
    expect(viewDetailsBtn.closest("a")).toBeNull();

    // Click "View Details ›"
    await user.click(viewDetailsBtn);

    // Verify employee-specific leave history table is visible
    expect(await screen.findByText("Critical project deadline")).toBeInTheDocument();
    expect(screen.getByText("Vacation")).toBeInTheDocument();
    expect(screen.getByText("3.0")).toBeInTheDocument();
    expect(screen.getByText("rejected")).toBeInTheDocument();

    // Verify year filter works
    const yearSelect = screen.getByRole("combobox");
    expect(yearSelect).toBeInTheDocument();
    await user.selectOptions(yearSelect, String(currentYear - 1));

    await waitFor(() => {
      expect(TimeLeaveApi.listLeaves).toHaveBeenCalledWith(
        expect.objectContaining({
          employee_id: "emp-1",
          date_from: `${currentYear - 1}-01-01`,
          date_to: `${currentYear - 1}-12-31`,
        })
      );
      expect(screen.getByText(new RegExp(`No leave requests found for ${currentYear - 1}`, "i"))).toBeInTheDocument();
    });
  });

  // Package 5 fix 10: a payroll tab whose request would be refused is not drawn, so a
  // click never ends in the red access popup.
  it("an employee on their own profile gets no Payslips tab and asks for no payslips", async () => {
    renderProfile(selfEmployeeUser);

    await screen.findByRole("heading", { level: 1, name: /Alice Smith/i });
    expect(screen.queryByRole("button", { name: /Payslips & Forms/ })).not.toBeInTheDocument();
    expect(PayrollApi.listEmployeePayslips).not.toHaveBeenCalled();
  });

  it("another employee gets neither payroll tab on a colleague's profile", async () => {
    renderProfile(otherEmployeeUser);

    await screen.findByRole("heading", { level: 1, name: /Alice Smith/i });
    expect(screen.queryByRole("button", { name: /Salary Details/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Payslips & Forms/ })).not.toBeInTheDocument();
  });

  it("HR with company grants sees both payroll tabs", async () => {
    renderProfile(hrUser);

    expect(await screen.findByRole("button", { name: /Salary Details/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Payslips & Forms/ })).toBeInTheDocument();
  });
});
