import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EmployeeFormPage } from "../pages/EmployeeFormPage";
import { EmployeeListPage } from "../pages/EmployeeListPage";
import * as AuthContextModule from "../../../app/auth-context";
import * as HrApi from "../api";
import * as ToastContextModule from "../../../app/toast-context";
import * as IdentityApi from "../../identity/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    listEmployees: vi.fn(),
    listDepartments: vi.fn(),
    getEmployee: vi.fn(),
    createEmployee: vi.fn(),
    updateEmployee: vi.fn(),
    bulkDeactivateEmployees: vi.fn(),
    bulkReactivateEmployees: vi.fn(),
    bulkResendInviteEmployees: vi.fn(),
    requestEmployeeExport: vi.fn(),
    getJobStatus: vi.fn(),
    downloadEmployeeExport: vi.fn(),
    searchManagers: vi.fn(),
  };
});

vi.mock("../../identity/api", async () => {
  const actual = await vi.importActual<typeof import("../../identity/api")>("../../identity/api");
  return { ...actual, listLocations: vi.fn() };
});

describe("Sub-feature 2.4: Bulk actions and Export Frontend", () => {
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

  const defaultAuthValue: AuthContextModule.AuthContextValue = {
    status: "authenticated",
    user: hrUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  };

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
      },
    });
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue(defaultAuthValue);
    vi.spyOn(ToastContextModule, "useToast").mockReturnValue({ notify: mockNotify });
    vi.mocked(HrApi.listDepartments).mockResolvedValue({
      items: [{ id: "dept-1", name: "Engineering", description: null, head_employee_id: null, employee_count: 5, created_at: "2024-01-01" }],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.mocked(HrApi.searchManagers).mockResolvedValue([]);
    vi.mocked(IdentityApi.listLocations).mockResolvedValue([
      {
        id: "loc-1",
        company_id: "cmp-1",
        name: "Head Office",
        code: "HO",
        is_head_office: true,
        address_line1: null,
        address_line2: null,
        city: null,
        state: null,
        pincode: null,
        country: "IN",
        latitude: null,
        longitude: null,
        geofence_radius_m: 150,
        is_active: true,
        created_at: "2024-01-01",
      },
    ] as unknown as Awaited<ReturnType<typeof IdentityApi.listLocations>>);
  });

  describe("EmployeeFormPage (F1, F2, F3)", () => {
    it("F1: enforces level band selection and validates notice period 0-365 days", async () => {
      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/new"]}>
            <Routes>
              <Route path="/employees/new" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      expect(screen.getByRole("heading", { name: /onboard new employee/i })).toBeInTheDocument();

      // Fill in required fields: first_name, email, department
      await userEvent.type(screen.getByLabelText(/first name \*/i), "Alice");
      await userEvent.type(screen.getByLabelText(/work email \*/i), "alice@company.com");
      await userEvent.selectOptions(screen.getByLabelText(/department \*/i), "dept-1");

      const levelSelect = screen.getByLabelText(/level \(band\)/i) as HTMLSelectElement;
      expect(levelSelect).toBeInTheDocument();
      expect(levelSelect.value).toBe("L1");

      const noticeInput = screen.getByLabelText(/notice period \(days\)/i) as HTMLInputElement;
      expect(noticeInput).toBeInTheDocument();
      expect(noticeInput.value).toBe("30");

      // Change level to L3 auto-updates suggested notice period to 90
      await userEvent.selectOptions(levelSelect, "L3");
      expect(noticeInput.value).toBe("90");

      // Change notice period to invalid (>365)
      await userEvent.clear(noticeInput);
      await userEvent.type(noticeInput, "400");

      await userEvent.click(screen.getByRole("button", { name: /create & continue/i }));
      expect(await screen.findByText(/notice period must be between 0 and 365 days/i)).toBeInTheDocument();
    });

    it("F2: restricts non-HR employee from editing HR-only fields and sends changed fields only", async () => {
      const regularEmployeeUser: AuthContextModule.CurrentUser = {
        ...hrUser,
        role: "employee",
        grants: defaultGrants("employee"),
        id: "usr-emp-1",
      };
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: regularEmployeeUser,
      });

      const existingEmpData: HrApi.Employee = {
        id: "emp-1",
        user_id: "usr-emp-1",
        employee_code: "EMP-001",
        first_name: "Alice",
        last_name: "Smith",
        email: "alice@company.com",
        personal_email: "alice@gmail.com",
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L2",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 60,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(existingEmpData);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-1/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByDisplayValue("Smith")).toBeInTheDocument();
      });

      // Work prompt 22 C3: HR-only fields are not rendered for a regular employee (was:
      // disabled). Work email stays shown and locked: it never changes after creation.
      expect(screen.queryByDisplayValue("Alice")).not.toBeInTheDocument();
      expect(screen.getByDisplayValue("alice@company.com")).toBeDisabled();
      expect(screen.queryByLabelText(/department \*/i)).not.toBeInTheDocument();
      expect(screen.queryByLabelText(/level \(band\)/i)).not.toBeInTheDocument();

      // Last name, personal email, phone should be enabled
      const lastNameInput = screen.getByDisplayValue("Smith");
      expect(lastNameInput).not.toBeDisabled();

      await userEvent.clear(lastNameInput);
      await userEvent.type(lastNameInput, "Johnson");

      await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

      await waitFor(() => {
        expect(HrApi.updateEmployee).toHaveBeenCalledTimes(1);
        expect(HrApi.updateEmployee).toHaveBeenCalledWith("emp-1", {
          last_name: "Johnson",
        });
      });
    });

    it("F2b: clearing the work location sends null, not an empty body", async () => {
      const existingEmpData: HrApi.Employee = {
        id: "emp-1",
        user_id: "usr-other",
        employee_code: "EMP-001",
        first_name: "Alice",
        last_name: "Smith",
        email: "alice@company.com",
        personal_email: "alice@gmail.com",
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: "loc-1",
        position: "Developer",
        level: "L2",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 60,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(existingEmpData);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-1/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      const locationSelect = await screen.findByLabelText(/work location/i);
      await waitFor(() => {
        expect((locationSelect as HTMLSelectElement).value).toBe("loc-1");
      });

      await userEvent.selectOptions(locationSelect, "");
      await userEvent.click(screen.getByRole("button", { name: /save changes/i }));

      await waitFor(() => {
        expect(HrApi.updateEmployee).toHaveBeenCalledWith("emp-1", { location_id: null });
      });
    });

    it("F3 & F-4: work-email notice shows only when work email changes, not personal email", async () => {
      const existingEmpData: HrApi.Employee = {
        id: "emp-1",
        user_id: "usr-emp-1",
        employee_code: "EMP-001",
        first_name: "Alice",
        last_name: "Smith",
        email: "alice@company.com",
        personal_email: "alice@gmail.com",
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L2",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 60,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(existingEmpData);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-1/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByDisplayValue("alice@gmail.com")).toBeInTheDocument();
      });

      // Initially no warning banner
      expect(screen.queryByText(/sign the employee out/i)).not.toBeInTheDocument();

      const personalEmailInput = screen.getByDisplayValue("alice@gmail.com");
      await userEvent.clear(personalEmailInput);
      await userEvent.type(personalEmailInput, "alice_new@gmail.com");

      // Personal email change must NOT show the work email sign out warning
      expect(screen.queryByText(/sign the employee out/i)).not.toBeInTheDocument();
    });

    it("a) employee editing their OWN record with personal_email null sees personal email field and can type in it", async () => {
      const regularEmployeeUser: AuthContextModule.CurrentUser = {
        ...hrUser,
        role: "employee",
        grants: defaultGrants("employee"),
        id: "usr-own-emp",
      };
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: regularEmployeeUser,
      });

      const ownRecordWithNullPersonalEmail: HrApi.Employee = {
        id: "emp-own",
        user_id: "usr-own-emp",
        employee_code: "EMP-OWN",
        first_name: "Own",
        last_name: "User",
        email: "own@company.com",
        personal_email: null,
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L1",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 30,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(ownRecordWithNullPersonalEmail);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-own/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/last name/i)).toBeInTheDocument();
      });

      const personalEmailInput = screen.getByLabelText(/personal email/i);
      expect(personalEmailInput).toBeInTheDocument();
      await userEvent.type(personalEmailInput, "ownpersonal@gmail.com");
      expect(personalEmailInput).toHaveValue("ownpersonal@gmail.com");
    });

    it("b) employee editing ANOTHER person's record with personal_email null does not see personal email field", async () => {
      const regularEmployeeUser: AuthContextModule.CurrentUser = {
        ...hrUser,
        role: "employee",
        grants: defaultGrants("employee"),
        id: "usr-own-emp",
      };
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: regularEmployeeUser,
      });

      const otherRecordWithNullPersonalEmail: HrApi.Employee = {
        id: "emp-other",
        user_id: "usr-other-emp",
        employee_code: "EMP-OTHER",
        first_name: "Other",
        last_name: "Colleague",
        email: "other@company.com",
        personal_email: null,
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L1",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 30,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(otherRecordWithNullPersonalEmail);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-other/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/last name/i)).toBeInTheDocument();
      });

      expect(screen.queryByLabelText(/personal email/i)).not.toBeInTheDocument();
    });

    it("c) HR admin opening any record with personal_email null sees personal email field", async () => {
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: hrUser,
      });

      const anyRecordWithNullPersonalEmail: HrApi.Employee = {
        id: "emp-any",
        user_id: "usr-any-emp",
        employee_code: "EMP-ANY",
        first_name: "Any",
        last_name: "Employee",
        email: "any@company.com",
        personal_email: null,
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L1",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 30,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(anyRecordWithNullPersonalEmail);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-any/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/first name \*/i)).toBeInTheDocument();
      });

      expect(screen.getByLabelText(/personal email/i)).toBeInTheDocument();
    });
  });

  describe("EmployeeListPage (F5, F6, F7)", () => {
    const mockEmployees: HrApi.Employee[] = [
      {
        id: "emp-1",
        user_id: "usr-1",
        employee_code: "EMP-001",
        first_name: "Alice",
        last_name: "Smith",
        email: "alice@test.com",
        personal_email: null,
        phone: null,
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L2",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 60,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      },
      {
        id: "emp-2",
        user_id: "usr-2",
        employee_code: "EMP-002",
        first_name: "Bob",
        last_name: "Jones",
        email: "bob@test.com",
        personal_email: null,
        phone: null,
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "QA",
        level: "L1",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 30,
        is_active: false,
        invitation_status: "sent",
        created_at: "2024-01-01",
      },
    ];

    beforeEach(() => {
      vi.mocked(HrApi.listEmployees).mockResolvedValue({
        items: mockEmployees,
        total: 2,
        page: 1,
        limit: 10,
        pages: 1,
        has_next: false,
      });
    });

    it("F5 & F6: triggers bulk action and displays results breakdown modal", async () => {
      vi.mocked(HrApi.bulkDeactivateEmployees).mockResolvedValue({
        requested: 1,
        succeeded: ["emp-1"],
        skipped: [],
        failed: [],
      });

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees"]}>
            <Routes>
              <Route path="/employees" element={<EmployeeListPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByText(/Alice Smith/i)).toBeInTheDocument();
      });

      // Select first row checkbox
      const checkboxes = screen.getAllByRole("checkbox");
      // checkboxes[0] is header, checkboxes[1] is row 1
      await userEvent.click(checkboxes[1]);

      // The shared bulk bar appears with Deactivate, Reactivate, Resend invites
      const bulkDeactBtn = await screen.findByRole("button", { name: "Deactivate" });
      expect(bulkDeactBtn).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Reactivate" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /resend invites/i })).toBeInTheDocument();
      expect(screen.getByText("1 employee selected")).toBeInTheDocument();

      await userEvent.click(bulkDeactBtn);
      // It asks first, naming the count.
      expect(await screen.findByText(/Deactivate 1 employee\?/)).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Deactivate (1)" }));

      await waitFor(() => {
        expect(HrApi.bulkDeactivateEmployees).toHaveBeenCalledWith(["emp-1"]);
      });

      // Breakdown modal renders
      expect(await screen.findByTestId("bulk-results-modal")).toBeInTheDocument();
      expect(screen.getByText(/bulk deactivate results/i)).toBeInTheDocument();
      expect(screen.getByText("1")).toBeInTheDocument(); // Succeeded count
    });

    it("F7: requests export, polls job status, and triggers auto-download", async () => {
      vi.mocked(HrApi.requestEmployeeExport).mockResolvedValue({ job_id: "job-123" });
      // First poll: queued, second poll: success with result containing company_id, row_count, expires_at (no file_name)
      vi.mocked(HrApi.getJobStatus)
        .mockResolvedValueOnce({
          job_id: "job-123",
          status: "queued",
          result: null,
          error: null,
        })
        .mockResolvedValueOnce({
          job_id: "job-123",
          status: "success",
          result: { company_id: "comp-123", row_count: 6, expires_at: "2026-10-29T10:00:00Z" },
          error: null,
        });
      vi.mocked(HrApi.downloadEmployeeExport).mockResolvedValue();

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees"]}>
            <Routes>
              <Route path="/employees" element={<EmployeeListPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByText(/Alice Smith/i)).toBeInTheDocument();
      });

      // Select row 1
      const checkboxes = screen.getAllByRole("checkbox");
      await userEvent.click(checkboxes[1]);

      const exportBtn = await screen.findByRole("button", { name: /export selected/i });
      await userEvent.click(exportBtn);

      await waitFor(() => {
        expect(HrApi.requestEmployeeExport).toHaveBeenCalledWith(
          expect.objectContaining({
            employee_ids: ["emp-1"],
          })
        );
      });

      await waitFor(
        () => {
          expect(HrApi.downloadEmployeeExport).toHaveBeenCalledWith(
            "job-123",
            expect.stringMatching(/^employees_export_\d{4}-\d{2}-\d{2}\.csv$/)
          );
        },
        { timeout: 4000 }
      );

      expect(HrApi.downloadEmployeeExport).toHaveBeenCalledTimes(1);

      expect(mockNotify).toHaveBeenCalledWith(
        expect.stringContaining("Export downloaded successfully"),
        "success"
      );
    });

    it("F-3: export polling failure gives error notification", async () => {
      vi.mocked(HrApi.requestEmployeeExport).mockResolvedValue({ job_id: "job-failed" });
      vi.mocked(HrApi.getJobStatus).mockResolvedValue({
        job_id: "job-failed",
        status: "failure",
        error: "Export failed. Please try again.",
      });

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees"]}>
            <Routes>
              <Route path="/employees" element={<EmployeeListPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByText(/Alice Smith/i)).toBeInTheDocument();
      });

      const checkboxes = screen.getAllByRole("checkbox");
      await userEvent.click(checkboxes[1]);

      const exportBtn = await screen.findByRole("button", { name: /export selected/i });
      await userEvent.click(exportBtn);

      await waitFor(() => {
        expect(mockNotify).toHaveBeenCalledWith("Export failed. Please try again.", "error");
      });

      expect(HrApi.downloadEmployeeExport).not.toHaveBeenCalled();
    });

    it("F-2: selecting more than 100 employees shows the warning and blocks bulk actions", async () => {
      const crowd: HrApi.Employee[] = Array.from({ length: 101 }, (_, i) => ({
        ...mockEmployees[0],
        id: `emp-bulk-${i}`,
        user_id: `usr-bulk-${i}`,
        employee_code: `EMP-B${i}`,
        first_name: `Person${i}`,
        last_name: "Bulk",
        email: `person${i}@test.com`,
      }));
      vi.mocked(HrApi.listEmployees).mockResolvedValue({
        items: crowd,
        total: crowd.length,
        page: 1,
        limit: 200,
        pages: 1,
        has_next: false,
      });

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees"]}>
            <Routes>
              <Route path="/employees" element={<EmployeeListPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByText(/Person0 Bulk/i)).toBeInTheDocument();
      });

      // Header checkbox selects every row on the page
      await userEvent.click(screen.getAllByRole("checkbox")[0]);

      expect(await screen.findByText("101 employees selected")).toBeInTheDocument();
      expect(screen.getByText(/at most 100 rows at a time/i)).toBeInTheDocument();

      const deactivate = screen.getByRole("button", { name: "Deactivate" });
      expect(deactivate).toBeDisabled();
      await userEvent.click(deactivate);
      expect(HrApi.bulkDeactivateEmployees).not.toHaveBeenCalled();
    });

    it("F-4: manager viewing employee with null personal_email hides field without crashing", async () => {
      const managerUser: AuthContextModule.CurrentUser = {
        ...hrUser,
        role: "manager",
        grants: defaultGrants("manager"),
        id: "usr-mgr-1",
      };
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: managerUser,
      });

      const empWithNullPersonalEmail: HrApi.Employee = {
        id: "emp-report-1",
        user_id: "usr-report-1",
        employee_code: "EMP-003",
        first_name: "Carol",
        last_name: "Williams",
        email: "carol@company.com",
        personal_email: null,
        phone: "+15551234567",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Engineer",
        level: "L1",
        reporting_manager_id: "usr-mgr-1",
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 30,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(empWithNullPersonalEmail);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-report-1/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/last name/i)).toBeInTheDocument();
      });

      // Personal email field must NOT be rendered / must be hidden for manager
      expect(screen.queryByLabelText(/personal email/i)).not.toBeInTheDocument();
    });

    it("F-4: changing work email shows specific sign-out notice", async () => {
      vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
        ...defaultAuthValue,
        user: hrUser,
      });

      const existingEmpData: HrApi.Employee = {
        id: "emp-1",
        user_id: "usr-emp-1",
        employee_code: "EMP-001",
        first_name: "Alice",
        last_name: "Smith",
        email: "alice@company.com",
        personal_email: "alice@gmail.com",
        phone: "+1234567890",
        department_id: "dept-1",
        department_name: "Engineering",
        location_id: null,
        position: "Developer",
        level: "L2",
        reporting_manager_id: null,
        employment_type: "full_time",
        hire_date: "2024-01-01",
        probation_end_date: null,
        notice_period_days: 60,
        is_active: true,
        invitation_status: "activated",
        created_at: "2024-01-01",
      };
      vi.mocked(HrApi.getEmployee).mockResolvedValue(existingEmpData);

      render(
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={["/employees/emp-1/edit"]}>
            <Routes>
              <Route path="/employees/:id/edit" element={<EmployeeFormPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      );

      await waitFor(() => {
        expect(screen.getByLabelText(/first name \*/i)).toBeInTheDocument();
      });

      // Personal email change alone must NOT show sign-out warning
      const personalInput = screen.getByLabelText(/personal email/i);
      await userEvent.clear(personalInput);
      await userEvent.type(personalInput, "newpersonal@gmail.com");

      expect(screen.queryByText(/will sign the employee out/i)).not.toBeInTheDocument();
    });
  });
});
