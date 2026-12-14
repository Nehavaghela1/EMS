import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DepartmentListPage } from "../pages/DepartmentListPage";
import * as AuthContextModule from "../../../app/auth-context";
import * as HrApi from "../api";
import * as IdentityApi from "../../identity/api";
import * as ToastContextModule from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    listDepartments: vi.fn(),
    listEmployees: vi.fn(),
    createDepartment: vi.fn(),
    updateDepartment: vi.fn(),
  };
});
vi.mock("../../identity/api", async () => {
  const actual = await vi.importActual<typeof import("../../identity/api")>("../../identity/api");
  return { ...actual, getCompanySettings: vi.fn() };
});

const base = { description: null, parent_id: null, code: null, created_at: "2026-01-01T00:00:00Z" };
const DEPTS: HrApi.Department[] = [
  {
    ...base,
    id: "d1",
    name: "Operations",
    head_employee_id: "e1",
    deputy_head_employee_id: "e2",
    employee_count: 3,
    headcount_limit: 2,
    over_limit: true,
    cost_centre: "CC-104",
    is_active: true,
  },
  { ...base, id: "d2", name: "Old Team", head_employee_id: null, employee_count: 0, is_active: false },
  { ...base, id: "d3", name: "Empty", head_employee_id: null, employee_count: 0, is_active: true },
];

function renderPage(role: "hr_admin" | "employee" = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u", email: "x@x.test", role, grants: defaultGrants(role), company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [] },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(ToastContextModule, "useToast").mockReturnValue({ notify: vi.fn() } as unknown as ReturnType<typeof ToastContextModule.useToast>);
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <DepartmentListPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("WP39: department configuration", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(HrApi.listDepartments).mockResolvedValue({ items: DEPTS, total: 3, page: 1, limit: 100, pages: 1, has_next: false });
    vi.mocked(HrApi.listEmployees).mockResolvedValue({
      items: [
        { id: "e1", first_name: "Asha", last_name: "Rao" },
        { id: "e2", first_name: "Ben", last_name: null },
      ],
      total: 2,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    } as never);
    vi.mocked(HrApi.updateDepartment).mockResolvedValue(DEPTS[0]);
    vi.mocked(HrApi.createDepartment).mockResolvedValue(DEPTS[0]);
    vi.mocked(IdentityApi.getCompanySettings).mockResolvedValue([
      { key: "hr.department_code_required", section: "departments", label: "Every department needs a code", value: true },
      { key: "hr.department_headcount_limit", section: "departments", label: "When a department is at its headcount limit", value: "block" },
      { key: "locale.timezone", section: "locale", label: "Time zone", value: "UTC" },
    ] as never);
  });

  it("shows head and deputy, headcount against the limit, cost centre and inactive status", async () => {
    renderPage();
    const row = (await screen.findByText("Operations")).closest("tr") as HTMLElement;
    expect(await within(row).findByText("Asha Rao")).toBeInTheDocument();
    expect(within(row).getByText("Deputy: Ben")).toBeInTheDocument();
    expect(within(row).getByText("3 / 2")).toHaveAttribute("title", "Over its headcount limit");
    expect(within(row).getByText("CC-104")).toBeInTheDocument();
    const old = screen.getByText("Old Team").closest("tr") as HTMLElement;
    expect(within(old).getByText("Inactive")).toBeInTheDocument();
  });

  it("deactivates an empty department, reactivates an inactive one, and cannot deactivate a staffed one", async () => {
    const user = userEvent.setup();
    renderPage();
    const staffed = (await screen.findByText("Operations")).closest("tr") as HTMLElement;
    expect(within(staffed).getByRole("button", { name: "Deactivate" })).toBeDisabled();
    const empty = screen.getByText("Empty").closest("tr") as HTMLElement;
    await user.click(within(empty).getByRole("button", { name: "Deactivate" }));
    await waitFor(() => expect(HrApi.updateDepartment).toHaveBeenCalledWith("d3", { is_active: false }));
    const old = screen.getByText("Old Team").closest("tr") as HTMLElement;
    await user.click(within(old).getByRole("button", { name: "Activate" }));
    await waitFor(() => expect(HrApi.updateDepartment).toHaveBeenCalledWith("d2", { is_active: true }));
  });

  it("creates a department with head, deputy, cost centre and headcount limit", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Operations");
    await user.click(screen.getByRole("button", { name: /\+ new department/i }));
    const form = screen.getByRole("button", { name: /create department/i }).closest("form") as HTMLFormElement;
    await user.type(within(form).getAllByRole("textbox")[0], "Support");
    await user.selectOptions(screen.getByLabelText("Head"), "e1");
    await user.selectOptions(screen.getByLabelText("Deputy head"), "e2");
    await user.type(screen.getByLabelText("Cost centre"), " CC-7 ");
    await user.type(screen.getByLabelText("Headcount limit"), "8");
    await user.click(screen.getByRole("button", { name: /create department/i }));
    await waitFor(() =>
      expect(HrApi.createDepartment).toHaveBeenCalledWith({
        name: "Support",
        description: undefined,
        head_employee_id: "e1",
        deputy_head_employee_id: "e2",
        cost_centre: "CC-7",
        headcount_limit: 8,
      }),
    );
  });

  it("refuses a headcount limit that is not a whole number above 0, without calling the server", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Operations");
    await user.click(screen.getByRole("button", { name: /\+ new department/i }));
    const form = screen.getByRole("button", { name: /create department/i }).closest("form") as HTMLFormElement;
    await user.type(within(form).getAllByRole("textbox")[0], "Support");
    await user.type(screen.getByLabelText("Headcount limit"), "0");
    await user.click(screen.getByRole("button", { name: /create department/i }));
    expect(await screen.findByText("Headcount limit must be a whole number above 0.")).toBeInTheDocument();
    expect(HrApi.createDepartment).not.toHaveBeenCalled();
  });

  it("shows the company's department rules with links to change them and who may manage departments", async () => {
    renderPage();
    const box = await screen.findByLabelText("Department rules");
    expect(within(box).getByText("Yes")).toBeInTheDocument();
    expect(within(box).getByText("block")).toBeInTheDocument();
    expect(within(box).queryByText(/Time zone/)).toBeNull();
    expect(within(box).getByRole("link", { name: "Change department rules" })).toHaveAttribute("href", "/settings/department-rules");
    expect(within(box).getByRole("link", { name: "Who can manage departments" })).toHaveAttribute("href", "/settings/permissions?area=people");
  });

  it("an employee sees no rules box, no head column and no actions", async () => {
    renderPage("employee");
    await screen.findByText("Operations");
    expect(screen.queryByLabelText("Department rules")).toBeNull();
    expect(screen.queryByText("Head / deputy")).toBeNull();
    expect(screen.queryByRole("button", { name: "Deactivate" })).toBeNull();
  });
});
