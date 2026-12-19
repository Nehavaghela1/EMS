import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { AppRouter } from "../router";
import { ToastProvider } from "../toast-context";
import { apiClient } from "../api-client";
import { ROUTE_ACCESS, canOpen } from "../routeAccess";
import type { CurrentUser } from "../auth-context";

/**
 * Work prompt 22 (C4 + C2): one access message for every 403, and every screen
 * opened through the permission matrix rather than a role list. Only the network
 * (the axios adapter) and the signed-in session are faked; the real router, layout,
 * guard and pages run.
 */

const ACCESS = "You do not have access to this";

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    status: mockUser ? "authenticated" : "unauthenticated",
    logout: vi.fn(),
    establishSession: vi.fn(),
  }),
}));

vi.mock("../timer-context", () => ({
  useTimer: () => ({ activeTimer: null, elapsedSeconds: 0, formatTime: () => "00:00:00", stopTimer: vi.fn() }),
}));

type Grant = { level: "view" | "operate" | "configure"; scope: string; mode: string };

function makeUser(role: CurrentUser["role"], grants: Record<string, Grant> = {}): CurrentUser {
  return {
    id: `usr-${role}`,
    email: `${role}@example.com`,
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: null,
    permissions: [],
    grants,
  } as CurrentUser;
}

const g = (level: Grant["level"], scope = "company"): Grant => ({ level, scope, mode: "default" });

/** Every request answers with `status`; 403 carries the server's own wording. */
let replyStatus = 0;
const sent: string[] = [];

function fakeAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  sent.push(`${(config.method ?? "get").toUpperCase()} ${config.url}`);
  if (!replyStatus) return Promise.reject(new AxiosError("Network Error", "ERR_NETWORK", config));
  const response = {
    status: replyStatus,
    statusText: "",
    data: { error: { code: "forbidden", message: "Insufficient permissions for payroll.runs.", details: null, request_id: "r1" } },
    headers: {},
    config,
  } as AxiosResponse;
  return Promise.reject(new AxiosError(`Request failed with status code ${replyStatus}`, "ERR_BAD_REQUEST", config, null, response));
}

function Where() {
  return <output data-testid="where">{useLocation().pathname}</output>;
}

function renderApp(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <ToastProvider>
          <AppRouter />
          <Where />
        </ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const originalAdapter = apiClient.defaults.adapter;

beforeEach(() => {
  replyStatus = 0;
  sent.length = 0;
  apiClient.defaults.adapter = fakeAdapter;
});

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
});

describe("C4: a 403 response", () => {
  it("shows 'You do not have access to this', not the server's wording or a blank page", async () => {
    replyStatus = 403;
    mockUser = makeUser("hr_admin", { "time_leave.holidays": g("configure") });
    renderApp("/holidays");

    expect((await screen.findAllByText(ACCESS)).length).toBeGreaterThan(0);
    expect(sent.length).toBeGreaterThan(0);
    expect(screen.queryByText(/Insufficient permissions/)).not.toBeInTheDocument();
  });

  it("reaches the caller with the access message and keeps the server's reason in details", async () => {
    replyStatus = 403;
    const failure = await apiClient.get("/payroll/runs").catch((e: AxiosError) => e);
    expect(failure).toBeInstanceOf(AxiosError);
    const data = (failure as AxiosError<{ error: { message: string; details: { reason: string } } }>).response?.data;
    expect(data?.error.message).toBe(ACCESS);
    expect(data?.error.details.reason).toBe("Insufficient permissions for payroll.runs.");
  });
});

describe("Package 5 fix 1: /payroll opens the structure first", () => {
  it("someone who may see structures lands on the structure page", async () => {
    mockUser = makeUser("owner");
    renderApp("/payroll");

    expect(await screen.findByTestId("where")).toHaveTextContent(/^\/payroll\/setup$/);
  });

  it("someone who may only see their payslip lands on it", async () => {
    mockUser = makeUser("employee", { "payroll.payslips": g("view", "own") });
    renderApp("/payroll");

    expect(await screen.findByTestId("where")).toHaveTextContent(/^\/payroll\/payslip$/);
  });
});

describe("C2: a route the user cannot open", () => {
  it("shows the access message in place and does not redirect", async () => {
    mockUser = makeUser("employee", { "payroll.payslips": g("view", "own") });
    renderApp("/payroll/run");

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByRole("heading", { name: ACCESS })).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent(/^\/payroll\/run$/);
    expect(sent.some((r) => r.includes("/payroll/runs"))).toBe(false);
  });

  it("opens the same route once the matrix grants the key", async () => {
    mockUser = makeUser("employee", { "payroll.runs": g("view") });
    renderApp("/payroll/run");

    await screen.findByTestId("where");
    expect(screen.queryByRole("heading", { name: ACCESS })).not.toBeInTheDocument();
  });
});

describe("C2: navigation follows the matrix", () => {
  /** The Payroll section opens itself on a payroll screen. Since package UI-03 its
   * pages sit under scope tabs (My Space, Team, Organization): every link on screen,
   * after opening each tab in turn. */
  async function payrollLinks() {
    await screen.findByRole("link", { name: "My payslips" });
    const hrefs = new Set(screen.queryAllByRole("link").map((l) => l.getAttribute("href")));
    for (const tab of screen.queryAllByRole("tab").map((t) => t.textContent ?? "")) {
      await userEvent.click(screen.getByRole("tab", { name: tab }));
      for (const l of screen.queryAllByRole("link")) hrefs.add(l.getAttribute("href"));
    }
    return [...hrefs];
  }

  it("a user without the key does not see the Pay Runs link", async () => {
    mockUser = makeUser("employee", { "payroll.payslips": g("view", "own") });
    renderApp("/payroll/payslip");

    const hrefs = await payrollLinks();
    expect(hrefs).toContain("/payroll/payslip");
    expect(hrefs).not.toContain("/payroll/run");
  });

  it("a user with the key does see the Pay Runs link", async () => {
    mockUser = makeUser("employee", { "payroll.payslips": g("view", "own"), "payroll.runs": g("view") });
    renderApp("/payroll/payslip");

    const hrefs = await payrollLinks();
    expect(hrefs).toContain("/payroll/run");
  });

  it("an owner still sees every payroll link and can open every company screen", async () => {
    mockUser = makeUser("owner");
    renderApp("/payroll/payslip");

    const hrefs = await payrollLinks();
    for (const to of ["/payroll/payslip", "/payroll/documents", "/payroll/run", "/payroll/setup", "/payroll/raises", "/payroll/reimbursements"]) {
      expect(hrefs).toContain(to);
    }
    const blocked = Object.keys(ROUTE_ACCESS).filter((p) => !p.startsWith("/admin") && !canOpen(mockUser, p));
    expect(blocked).toEqual([]);
  });
});

describe("C3: a control the user cannot use is not rendered", () => {
  const cases = [
    { path: "/departments", key: "hr.departments", seeOnly: g("view"), use: g("configure"), control: /new department/i },
    { path: "/projects", key: "projects.projects", seeOnly: g("view", "own"), use: g("operate", "team"), control: /create project/i },
    { path: "/holidays", key: "time_leave.holidays", seeOnly: g("view"), use: g("configure"), control: /import/i },
  ];

  for (const c of cases) {
    it(`${c.path}: without ${c.key} at the needed level the control is absent, not disabled`, async () => {
      mockUser = makeUser("employee", { [c.key]: c.seeOnly });
      renderApp(c.path);

      await screen.findByTestId("where");
      expect(screen.queryByRole("heading", { name: ACCESS })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: c.control })).not.toBeInTheDocument();
    });

    it(`${c.path}: with ${c.key} at the needed level the control is shown`, async () => {
      mockUser = makeUser("employee", { [c.key]: c.use });
      renderApp(c.path);

      expect(await screen.findByRole("button", { name: c.control })).toBeEnabled();
    });

    it(`${c.path}: an owner sees the control`, async () => {
      mockUser = makeUser("owner");
      renderApp(c.path);

      expect(await screen.findByRole("button", { name: c.control })).toBeEnabled();
    });
  }
});
