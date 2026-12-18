import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import type { CurrentUser, UserRole } from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { TimerProvider } from "../../../app/timer-context";
import { DEFAULT_GRANTS } from "../../../test-utils/defaultGrants";
import { DashboardPage } from "../pages/DashboardPage";
import { EmployeeDashboard } from "../dashboards/EmployeeDashboard";
import { ApprovalCard } from "../components/ApprovalCard";

/**
 * Package UI-03 §7 tests 5 to 9: four dashboards, the saved arrangement, and approvals
 * actioned on their card. Who may decide what is the server's rule (backend tests);
 * here: what each person sees, what is requested, and that nothing navigates.
 */

let mockUser: CurrentUser | null = null;

vi.mock("../../../app/auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    status: "authenticated",
    logout: vi.fn(),
    establishSession: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

function person(role: UserRole): CurrentUser {
  return {
    id: `usr-${role}`,
    email: `${role}@example.com`,
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: `emp-${role}`, first_name: "Pat", last_name: role },
    permissions: [],
    grants: DEFAULT_GRANTS[role],
  } as unknown as CurrentUser;
}

const DASHBOARD_FOR: Record<string, unknown> = {
  employee: { role: "employee", generated_at: "2026-01-01T00:00:00Z", data: { attendance_this_month: {}, leave_balances: [], pending_requests: 0 } },
  manager: { role: "manager", generated_at: "2026-01-01T00:00:00Z", data: { team_headcount: 2, team_present_today: 1, team_leave_requests_awaiting: 1 } },
  owner: { role: "owner", generated_at: "2026-01-01T00:00:00Z", data: { headcount: 3, present_today: 2, on_leave_today: 0, pending_leave_requests: 0, recent_hires: [], department_distribution: { Sales: 2, Ops: 1 } } },
};

/** The server, in memory. Dashboard layouts persist across renders (a new device is a
 * fresh QueryClient against the same server). Everything else answers empty. */
let layouts: Record<string, Array<{ id: string; visible: boolean }>> = {};
let requests: { method: string; url: string; data: unknown; params: unknown }[] = [];

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  requests.push({ method, url, data: body, params: config.params });
  let data: unknown = Object.assign([], { items: [], total: 0, page: 1, pages: 0 });
  const layout = url.match(/^\/dashboard-layouts\/(\w+)$/);
  if (layout && method === "put") {
    layouts[layout[1]] = body.cards;
    data = { dashboard_type: layout[1], cards: body.cards, updated_at: "2026-01-01T00:00:00Z" };
  } else if (layout) {
    data = { dashboard_type: layout[1], cards: layouts[layout[1]] ?? [], updated_at: null };
  } else if (url === "/dashboard") {
    data = DASHBOARD_FOR[mockUser?.role ?? "employee"];
  } else if (url.startsWith("/shifts/assigned") || url.startsWith("/performance/pips/active")) {
    data = null;
  } else if (method !== "get") {
    data = { id: "x", status: "ok" };
  }
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function Where() {
  const loc = useLocation();
  return <div data-testid="where">{loc.pathname + loc.search}</div>;
}

function renderAt(path: string, ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <TimerProvider>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route
                path="*"
                element={
                  <>
                    {ui}
                    <Where />
                  </>
                }
              />
            </Routes>
          </MemoryRouter>
        </TimerProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const original = apiClient.defaults.adapter;
beforeEach(() => {
  layouts = {};
  requests = [];
  apiClient.defaults.adapter = adapter;
});
afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
});

const cardTitles = () => screen.queryAllByRole("heading", { level: 3 }).map((h) => h.textContent);

describe("role dashboards", () => {
  it("5. the employee dashboard draws none of the manager or HR cards", async () => {
    mockUser = person("employee");
    renderAt("/dashboard?space=my&tab=dashboard", <DashboardPage />);
    await screen.findByRole("heading", { name: "Leave balance" });
    const titles = cardTitles();
    expect(titles).toEqual(
      expect.arrayContaining(["Leave balance", "My goals", "My pending requests", "Latest payslip"]),
    );
    for (const managerOnly of ["Waiting on you", "Open approvals", "Probation ending in 30 days", "Attendance exceptions this month", "My team", "Payroll run", "Payroll cost"]) {
      expect(titles).not.toContain(managerOnly);
    }
    // No approval card, and no request for anyone else's records.
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(requests.some((r) => r.url === "/approvals/inbox" || r.url === "/payroll/reimbursements")).toBe(false);
  });

  it("6. the manager dashboard asks only team-scoped endpoints, nothing company-wide", async () => {
    mockUser = person("manager");
    renderAt("/dashboard?space=team&tab=overview", <DashboardPage />);
    await screen.findByRole("heading", { name: "Waiting on you" });
    await screen.findByRole("heading", { name: "My team" });
    await waitFor(() => expect(requests.some((r) => r.url === "/leaves")).toBe(true));

    // Endpoints that need a company-wide grant (tests/security/route_permissions.py).
    const COMPANY_ONLY = ["/employees/reports/attrition", "/payroll/runs", "/performance/summaries", "/employees/clearance-queue"];
    const urls = requests.map((r) => r.url);
    for (const endpoint of COMPANY_ONLY) expect(urls.filter((u) => u.startsWith(endpoint)), endpoint).toEqual([]);
    expect(urls.some((u) => u.startsWith("/platform/"))).toBe(false);
    // No list is widened by a company filter from the browser.
    for (const r of requests) {
      expect(JSON.stringify(r.params ?? {})).not.toContain("company_id");
    }
    expect(cardTitles()).not.toContain("Payroll cost");
  });

  it("7. a saved arrangement comes back on a fresh client", async () => {
    mockUser = person("employee");
    const first = renderAt("/dashboard?space=my&tab=dashboard", <EmployeeDashboard />);
    await screen.findByRole("heading", { name: "My goals" });

    await userEvent.click(screen.getByRole("button", { name: "Customize" }));
    const dialog = screen.getByRole("dialog", { name: "Customize dashboard" });
    await userEvent.click(within(dialog).getByRole("checkbox", { name: "My goals" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Move Latest payslip up" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Save layout" }));

    const put = requests.find((r) => r.method === "put" && r.url === "/dashboard-layouts/employee");
    expect(put).toBeDefined();
    const sent = (put!.data as { cards: Array<{ id: string; visible: boolean }> }).cards;
    expect(sent.find((c) => c.id === "goals")?.visible).toBe(false);
    expect(sent.findIndex((c) => c.id === "payslip")).toBeLessThan(sent.findIndex((c) => c.id === "requests"));
    first.unmount();

    // A new device: nothing cached, a brand-new QueryClient, the same server.
    renderAt("/dashboard?space=my&tab=dashboard", <EmployeeDashboard />);
    await screen.findByRole("heading", { name: "Latest payslip" });
    const titles = cardTitles();
    expect(titles).not.toContain("My goals");
    expect(titles.indexOf("Latest payslip")).toBeLessThan(titles.indexOf("My pending requests"));
  });

  it("the organization dashboard has no greeting", async () => {
    mockUser = person("owner");
    renderAt("/dashboard?space=org&tab=dashboard", <DashboardPage />);
    await screen.findByRole("heading", { name: "Payroll cost" });
    expect(screen.queryByText(/good (morning|afternoon|evening)|welcome|hello/i)).toBeNull();
  });
});

describe("ApprovalCard", () => {
  beforeEach(() => {
    mockUser = person("manager");
  });

  it("8. approve works on the card without leaving the page", async () => {
    renderAt("/dashboard?space=team&tab=overview", <ApprovalCard type="leave" id="lv-1" title="Ravi" summary="2 days" details="Family event" />);
    await userEvent.click(screen.getByRole("button", { name: "View" }));
    expect(screen.getByRole("region", { name: "Details" })).toHaveTextContent("Family event");
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Approved");
    expect(requests).toContainEqual(expect.objectContaining({ method: "put", url: "/leaves/lv-1", data: { status: "approved" } }));
    expect(screen.getByTestId("where").textContent).toBe("/dashboard?space=team&tab=overview");
  });

  it("8. reject works on the card without leaving the page, and sends the reason", async () => {
    renderAt("/dashboard?space=team&tab=overview", <ApprovalCard type="reimbursement" id="rb-1" title="Ravi" summary="Travel" />);
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    await userEvent.type(screen.getByLabelText("Reason for rejecting"), "No receipt attached");
    await userEvent.click(screen.getByRole("button", { name: "Confirm reject" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Rejected");
    expect(requests).toContainEqual(
      expect.objectContaining({
        method: "put",
        url: "/payroll/reimbursements/rb-1",
        data: { action: "reject", rejection_reason: "No receipt attached" },
      }),
    );
    expect(screen.getByTestId("where").textContent).toBe("/dashboard?space=team&tab=overview");
  });

  it("9. an empty reason is refused and nothing is sent", async () => {
    renderAt("/", <ApprovalCard type="request" id="ap-1" title="Ravi" summary="Profile change" />);
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    await userEvent.type(screen.getByLabelText("Reason for rejecting"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Confirm reject" }));

    expect(screen.getByRole("alert")).toHaveTextContent("A reason is required to reject.");
    expect(requests.filter((r) => r.method !== "get")).toEqual([]);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
