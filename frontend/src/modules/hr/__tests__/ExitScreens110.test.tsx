import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SettingsPage } from "../../identity/pages/SettingsPage";
import { ClearanceQueuePage } from "../pages/ClearanceQueuePage";
import * as hr from "../api";
import * as identity from "../../identity/api";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import * as ToastContextModule from "../../../app/toast-context";

/** Package 1.10 (closes the 2.6 gaps): withdraw, exit-scheduled status, clearance queue. */

const notify = vi.fn();
const daysFromToday = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);

function me(extra: Partial<hr.Employee>): hr.Employee {
  return {
    id: "emp-1",
    first_name: "Asha",
    last_name: "Rao",
    email: "asha@acme.test",
    employee_code: "E1",
    employment_type: "full_time",
    hire_date: "2025-01-01",
    notice_period_days: 30,
    ...extra,
  } as hr.Employee;
}

function renderSettings(employee: hr.Employee) {
  vi.spyOn(hr, "getMyEmployee").mockResolvedValue(employee);
  vi.spyOn(hr, "listDepartments").mockResolvedValue({ items: [], total: 0 } as never);
  vi.spyOn(hr, "listExitReasons").mockResolvedValue([]);
  vi.spyOn(identity, "getMyCompany").mockResolvedValue({ id: "c", name: "Acme", code: "ACME", country: "IN" } as never);
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "asha@acme.test",
      role: "employee",
      company_id: "c",
      is_active: true,
      must_change_password: false,
      employee: { id: "emp-1", employee_code: "E1", first_name: "Asha", last_name: "Rao", department_id: null, position: null },
      permissions: [],
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("1.10 exit screens", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    notify.mockReset();
    vi.spyOn(ToastContextModule, "useToast").mockReturnValue({ notify });
  });

  it("the employee can withdraw a pending resignation", async () => {
    const user = userEvent.setup();
    const withdraw = vi.spyOn(hr, "withdrawResignation").mockResolvedValue(me({}));
    renderSettings(me({ resignation_status: "submitted", resignation_date: daysFromToday(-1), last_working_date: daysFromToday(29) }));
    await user.click(await screen.findByRole("button", { name: "Withdraw resignation" }));
    expect(withdraw).toHaveBeenCalledWith("emp-1");
    expect(notify).toHaveBeenCalledWith("Resignation withdrawn.", "success");
  });

  it("an approved exit before the last day shows Exit scheduled, with no withdraw button", async () => {
    renderSettings(me({ resignation_status: "approved", last_working_date: daysFromToday(10) }));
    expect(await screen.findByText(/^Exit scheduled for /)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw resignation" })).not.toBeInTheDocument();
  });

  it("from the last day on it shows Exited", async () => {
    renderSettings(me({ resignation_status: "approved", last_working_date: daysFromToday(-1) }));
    expect(await screen.findByText("Exited")).toBeInTheDocument();
  });

  it("the clearance queue lists who is waiting and for which sign-off", async () => {
    vi.spyOn(hr, "listClearanceQueue").mockResolvedValue({
      items: [
        { id: "e9", employee_code: "E9", name: "Ravi Nair", department_name: "Sales", last_working_date: "2026-12-31", it_clearance: true, hr_clearance: false, finance_clearance: false, own_clearance_flag: false },
      ],
      total: 1,
      page: 1,
      limit: 50,
      pages: 1,
      has_next: false,
    } as never);
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u2", email: "hr@acme.test", role: "hr_admin", company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [] },
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter><ClearanceQueuePage /></MemoryRouter>
      </QueryClientProvider>,
    );
    const region = await screen.findByRole("region", { name: "Clearance queue" });
    const table = within(region).getByRole("table");
    const row = within(table).getAllByRole("row")[1];
    expect(within(row).getByRole("link", { name: "Ravi Nair" })).toHaveAttribute("href", "/employees/e9");
    expect(within(row).getAllByLabelText("Done")).toHaveLength(1);
    expect(within(row).getAllByLabelText("Waiting")).toHaveLength(2);
  });
});
