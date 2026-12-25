import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse } from "axios";
import type { ReactNode } from "react";
import { ProjectsListPage } from "../pages/ProjectsListPage";
import { ProjectDetailPage } from "../pages/ProjectDetailPage";
import { ProjectsTimePage } from "../pages/ProjectsTimePage";
import { TimesheetsPage } from "../pages/TimesheetsPage";
import * as api from "../api";
import { projectsTimeApi, type IssueItem, type RunningTimer } from "../api/projectsTimeApi";
import type { Project, ProjectSummary, TimeEntry } from "../types";
import * as hrApi from "../../hr/api";
import * as savedViews from "../../../shared/api/savedViews";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { TimerProvider } from "../../../app/timer-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Package 20: the projects list screens take saved views through the shared list
 * header. Only the network layer is mocked. */

vi.mock("../api");
vi.mock("../../hr/api");

function signIn(employeeId = "emp-mgr") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-1",
      email: "admin@company.com",
      role: "hr_admin",
      grants: defaultGrants("hr_admin"),
      company_id: "comp-1",
      is_active: true,
      must_change_password: false,
      permissions: [],
      employee: {
        id: employeeId,
        employee_code: "EMP-900",
        first_name: "Admin",
        last_name: "User",
        department_id: null,
        position: null,
      },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function view(entity: SavedViewEntity, columns: string[]): SavedView {
  return {
    id: `v-${entity}`,
    entity,
    name: "Mine",
    is_default: true,
    is_company_default: false,
    visibility: "private",
    columns,
    criteria: [],
    layout: { widths: {}, frozen: 0, density: "comfortable" },
    shares: [],
    created_by: "u-1",
    is_mine: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  };
}

function withViews(views: SavedView[]) {
  vi.spyOn(savedViews, "listSavedViews").mockImplementation(async (entity) => views.filter((v) => v.entity === entity));
}

function renderWith(node: ReactNode, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <ToastProvider>
      <TimerProvider>
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
        </QueryClientProvider>
      </TimerProvider>
    </ToastProvider>,
  );
}

function ok<T>(data: T): AxiosResponse<T> {
  return { data, status: 200, statusText: "OK", headers: {}, config: {} } as unknown as AxiosResponse<T>;
}

const PROJECT: Project = {
  id: "proj-1",
  company_id: "comp-1",
  name: "Enterprise ERP System",
  code: "ERP-001",
  description: "Core ERP modernization",
  status: "active",
  start_date: "2026-01-01",
  deadline: "2026-12-31",
  budget: 50000,
  client_name: "Acme Corp",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const SUMMARY: ProjectSummary = {
  project: PROJECT,
  total_tasks: 0,
  completed_tasks: 0,
  overdue_tasks: 0,
  completion_percentage: 0,
  total_logged_hours: 0,
  total_billable_hours: 0,
  members_count: 0,
  milestones_count: 0,
  completed_milestones_count: 0,
  budget_spent: 0,
  budget_remaining: 50000,
  delivery_health: "On Schedule",
  approved_billable_hours: 0,
  approved_logged_hours: 0,
};

function entry(over: Partial<TimeEntry>): TimeEntry {
  return {
    id: "te-1",
    company_id: "comp-1",
    project_id: "proj-1",
    project_name: "Enterprise ERP System",
    employee_id: "emp-1",
    employee_name: "Alice Smith",
    date: "2026-11-16",
    hours: 7.5,
    description: "Built API endpoints",
    is_billable: true,
    status: "submitted",
    created_at: "2026-11-16T18:00:00Z",
    updated_at: "2026-11-16T18:00:00Z",
    ...over,
  };
}

function headers(): string[] {
  return screen.getAllByRole("columnheader").map((h) => h.textContent ?? "");
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
  signIn();
  vi.mocked(api.fetchProjects).mockResolvedValue([PROJECT]);
  vi.mocked(api.fetchTasks).mockResolvedValue([]);
  vi.mocked(hrApi.listEmployees).mockResolvedValue({ items: [], total: 0, page: 1, limit: 100, pages: 1, has_next: false });
  vi.mocked(hrApi.listGroups).mockResolvedValue([]);
});

describe("projects list", () => {
  it("draws the shared list header and the person's default view columns", async () => {
    withViews([view("projects", ["name", "status"])]);
    renderWith(<ProjectsListPage />);
    expect(await screen.findByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Project", "Status", ""]));
    expect(screen.getByText("Enterprise ERP System")).toBeInTheDocument();
    expect(screen.queryByText("ERP-001")).not.toBeInTheDocument();
  });
});

describe("project time logs tab", () => {
  it("draws the list header and only the view's two columns", async () => {
    vi.mocked(api.fetchProjectSummary).mockResolvedValue(SUMMARY);
    vi.mocked(api.fetchProjectMembers).mockResolvedValue([]);
    vi.mocked(api.fetchMilestones).mockResolvedValue([]);
    vi.mocked(api.fetchProjectDocuments).mockResolvedValue([]);
    vi.mocked(api.fetchTimeEntries).mockResolvedValue([entry({ status: "approved" })]);
    withViews([view("time_entries", ["date", "hours"])]);
    const user = userEvent.setup();
    renderWith(
      <Routes>
        <Route path="/projects/:id" element={<ProjectDetailPage />} />
      </Routes>,
      "/projects/proj-1",
    );
    await user.click(await screen.findByRole("button", { name: /Time Logs/ }));
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Date", "Hours"]));
    expect(screen.getByText("7.5 hrs")).toBeInTheDocument();
  });
});

describe("projects time page issues", () => {
  it("draws the list header and only the view's two columns", async () => {
    const issue: IssueItem = {
      id: "i1",
      project_id: "proj-1",
      title: "Login is slow",
      description: null,
      severity: "high",
      status: "open",
      reporter_id: null,
      assigned_to: null,
      due_date: null,
      created_at: "2026-12-01T00:00:00Z",
    };
    vi.spyOn(projectsTimeApi, "getTimer").mockResolvedValue(ok<RunningTimer | null>(null));
    vi.spyOn(projectsTimeApi, "getWeeklyGrid").mockRejectedValue(new Error("not needed"));
    vi.spyOn(projectsTimeApi, "listIssues").mockResolvedValue(ok([issue]));
    withViews([view("issues", ["title", "status"])]);
    const user = userEvent.setup();
    renderWith(<ProjectsTimePage />);
    await user.click(screen.getByRole("button", { name: "Issues" }));
    expect(await screen.findByText("Login is slow")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Title", "Status"]));
    expect(screen.queryByText("high")).not.toBeInTheDocument();
  });
});

describe("timesheets", () => {
  it("my logs: the list header and the time entries view's two columns", async () => {
    signIn("emp-1");
    vi.mocked(api.fetchTimeEntries).mockResolvedValue([entry({})]);
    withViews([view("time_entries", ["date", "status"])]);
    renderWith(<TimesheetsPage />);
    expect(await screen.findByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Date", "Status", ""]));
  });

  it("approvals queue: the timesheets view's two columns, and the bulk bar approves only submitted rows", async () => {
    vi.mocked(api.fetchTimeEntries).mockResolvedValue([
      entry({ id: "te-1", status: "submitted" }),
      entry({ id: "te-2", employee_id: "emp-2", employee_name: "Bob Jones", status: "approved" }),
    ]);
    vi.mocked(api.approveRejectTimeEntry).mockResolvedValue(entry({ status: "approved" }));
    withViews([view("timesheets", ["employee", "status"])]);
    const user = userEvent.setup();
    renderWith(<TimesheetsPage />, "/?tab=approval");
    expect(await screen.findByText("Bob Jones")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["", "Employee", "Status", "Actions"]));

    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    expect(within(bar).getByRole("status")).toHaveTextContent("2 entries selected");
    await user.click(within(bar).getByRole("button", { name: "Approve" }));
    await user.click(screen.getByRole("button", { name: "Approve (2)" }));
    await waitFor(() => expect(api.approveRejectTimeEntry).toHaveBeenCalledTimes(1));
    expect(api.approveRejectTimeEntry).toHaveBeenCalledWith("te-1", "approved");
  });
});
