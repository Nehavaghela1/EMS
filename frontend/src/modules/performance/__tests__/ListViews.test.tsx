import type { ReactElement } from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import * as cycleApi from "../api/cycleRun";
import * as perfApi from "../api";
import * as templateApi from "../templateApi";
import * as hrApi from "../../hr/api";
import { AppraisalCycleListPage } from "../pages/AppraisalCycleListPage";
import { AppraisalCycleDetailPage } from "../pages/AppraisalCycleDetailPage";
import { AppraisalTemplatesPage } from "../pages/AppraisalTemplatesPage";
import { MyReviewsPage } from "../pages/MyReviewsPage";
import { MyGoalsPage } from "../pages/MyGoalsPage";
import { TeamGoalsPage } from "../pages/TeamGoalsPage";
import { PerformanceSummariesPage } from "../pages/PerformanceSummariesPage";

/**
 * Package 20: every converted performance list draws the shared ListHeader, and the
 * person's own default saved view decides which columns show. The page data comes from
 * the same api spies the module's other tests use; saved views come through the axios
 * adapter, so the real hook and header ask the server for them.
 */

let stored: SavedView[] = [];
const original = apiClient.defaults.adapter;

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const url = config.url ?? "";
  const method = (config.method ?? "get").toLowerCase();
  const entity = (config.params as { entity?: string } | undefined)?.entity;
  const data: unknown = url === "/saved-views" && method === "get" ? stored.filter((v) => !entity || v.entity === entity) : [];
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function myDefault(entity: SavedViewEntity, columns: string[]): SavedView {
  return {
    id: `view-${entity}`,
    entity,
    name: "Two columns",
    is_default: true,
    is_company_default: false,
    visibility: "private",
    columns,
    criteria: [],
    layout: { widths: {}, frozen: 0, density: "comfortable" },
    shares: [],
    created_by: "u1",
    is_mine: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function signIn(role: "hr_admin" | "manager" | "employee") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "u1@acme.test",
      role,
      company_id: "c",
      is_active: true,
      must_change_password: false,
      employee: { id: "emp-1", employee_code: "E1", first_name: "Asha", last_name: "Rao" },
      permissions: [],
      grants: defaultGrants(role),
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderAt(el: ReactElement, path = "/", routePath = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={routePath} element={el} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

/** The column headers that name a data column (pinned action columns left out). */
function dataHeaders(pinned: string[] = []): string[] {
  return screen
    .getAllByRole("columnheader")
    .map((th) => (th.textContent ?? "").replace(/[▲▼]/g, "").trim())
    .filter((t) => t !== "" && !pinned.includes(t));
}

beforeEach(() => {
  vi.restoreAllMocks();
  stored = [];
  apiClient.defaults.adapter = adapter;
});

afterEach(() => {
  apiClient.defaults.adapter = original;
  cleanup();
});

const CYCLE_ROW: cycleApi.CycleListItem = {
  id: "cy1",
  name: "FY26 appraisal",
  kind: "appraisal",
  state: "running",
  start_date: "2025-04-01",
  end_date: "2026-03-31",
  population: 12,
  progress: { self_submitted: 3, multi_rater_submitted: 0, reviews_complete: 1, published: 0 },
};

describe("Appraisal cycles list", () => {
  beforeEach(() => {
    signIn("hr_admin");
    vi.spyOn(cycleApi, "listCycles").mockResolvedValue([CYCLE_ROW]);
    vi.spyOn(perfApi, "getPerformanceReport").mockRejectedValue(new Error("no grant"));
  });

  it("draws the list header", async () => {
    renderAt(<AppraisalCycleListPage />);
    expect(await screen.findByText("FY26 appraisal")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("appraisal_cycles", ["name", "pop"])];
    renderAt(<AppraisalCycleListPage />);
    expect(await screen.findByText("FY26 appraisal")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders()).toEqual(["Cycle", "People"]));
  });
});

const TEMPLATE: templateApi.AppraisalTemplate = {
  id: "t-1",
  company_id: "c",
  created_at: "2026-12-01T00:00:00Z",
  cycle_count: 2,
  name: "Annual with hike",
  description: null,
  includes_self_review: true,
  includes_multi_rater: false,
  includes_manager_review: true,
  includes_normalization: false,
  is_active: true,
  multi_rater_selected_by: "employee_or_manager",
  multi_rater_min: 0,
  multi_rater_max: 5,
  multi_rater_add_reportees_default: false,
  multi_rater_can_view_self_appraisal: false,
  weights_enabled: false,
  rating_type: "stars",
  rating_decimal_places: 1,
  rating_allow_na: false,
  restrict_editing_final_rating: false,
  normalization_distribution: null,
  publish_mode: "manual",
  allow_employee_feedback: false,
  round_off_score: false,
  hide_score_from_appraisee: false,
  hide_score_from_multi_raters: false,
  hide_score_from_reviewers: false,
  include_empty_modules: true,
  show_rating_guideline: false,
};

describe("Appraisal templates", () => {
  beforeEach(() => {
    signIn("hr_admin");
    vi.spyOn(templateApi, "listAppraisalTemplates").mockResolvedValue([TEMPLATE]);
    vi.spyOn(templateApi, "listMultiRaterTypes").mockResolvedValue([]);
  });

  it("draws the list header", async () => {
    renderAt(<AppraisalTemplatesPage />);
    expect(await screen.findByText("Annual with hike")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("appraisal_templates", ["name", "cycles"])];
    renderAt(<AppraisalTemplatesPage />);
    expect(await screen.findByText("Annual with hike")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders(["Actions"])).toEqual(["Template", "Cycles"]));
  });
});

const QUEUE: cycleApi.QueueRow = {
  cycle_id: "cy1",
  cycle_name: "FY26 appraisal",
  employee_id: "emp-2",
  employee_name: "Bina Shah",
  form_type: "manager",
  level_order: 1,
  deadline: "2026-12-31",
  status: "draft",
  locked: false,
  can_choose_raters: false,
};

describe("Reviews I owe", () => {
  beforeEach(() => {
    signIn("manager");
    vi.spyOn(cycleApi, "fetchMyReviews").mockResolvedValue([QUEUE]);
  });

  it("draws the list header", async () => {
    renderAt(<MyReviewsPage />);
    expect(await screen.findByText("Bina Shah")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("reviews", ["who", "deadline"])];
    renderAt(<MyReviewsPage />);
    expect(await screen.findByText("Bina Shah")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders()).toEqual(["Employee", "Deadline"]));
  });
});

const ACTIVE_CYCLE: perfApi.PerformanceCycle = {
  id: "cycle-1",
  name: "Q4 2026 Annual Cycle",
  cycle_type: "annual",
  start_date: "2026-10-01",
  end_date: "2026-12-31",
  status: "active",
  self_review_deadline: "2026-11-15",
  manager_review_deadline: "2026-12-01",
  created_at: "2026-09-15T00:00:00Z",
};

const GOAL: perfApi.PerformanceGoal = {
  id: "goal-1",
  employee_id: "emp-1",
  cycle_id: "cycle-1",
  title: "Complete Core Engine",
  description: "Deliver high performance execution",
  weightage: "100.00",
  target_value: "100%",
  status: "in_progress",
  approval_status: "approved",
  self_rating: null,
  self_comments: null,
  created_at: "2026-10-02T00:00:00Z",
};

function goalsNetwork() {
  vi.spyOn(perfApi, "listPerformanceCycles").mockResolvedValue({
    items: [ACTIVE_CYCLE],
    total: 1,
    page: 1,
    limit: 20,
    pages: 1,
    has_next: false,
  });
  vi.spyOn(perfApi, "listPerformanceGoals").mockResolvedValue([GOAL]);
  vi.spyOn(perfApi, "getActivePIP").mockResolvedValue(null);
}

describe("My goals", () => {
  beforeEach(() => {
    signIn("employee");
    goalsNetwork();
  });

  it("draws the list header", async () => {
    renderAt(<MyGoalsPage />);
    expect(await screen.findByText("Complete Core Engine")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("goals", ["title", "weightage"])];
    renderAt(<MyGoalsPage />);
    expect(await screen.findByText("Complete Core Engine")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders(["Actions"])).toEqual(["Goal Title", "Weightage"]));
  });
});

describe("Team goals", () => {
  beforeEach(() => {
    signIn("manager");
    goalsNetwork();
    vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
      items: [{ id: "emp-3", employee_code: "E3", first_name: "Bob", last_name: "Builder" } as hrApi.Employee],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
  });

  it("draws the list header", async () => {
    renderAt(<TeamGoalsPage />);
    expect(await screen.findByText("Complete Core Engine")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("team_goals", ["status", "self_rating"])];
    renderAt(<TeamGoalsPage />);
    expect(await screen.findByText("in_progress")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders(["Actions"])).toEqual(["Status", "Self Rating"]));
  });
});

describe("Performance summaries", () => {
  beforeEach(() => {
    signIn("hr_admin");
    vi.spyOn(perfApi, "listPerformanceCycles").mockResolvedValue({
      items: [ACTIVE_CYCLE],
      total: 1,
      page: 1,
      limit: 50,
      pages: 1,
      has_next: false,
    });
    vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
      items: [{ id: "emp-1", employee_code: "EMP001", first_name: "Alice", last_name: "Smith" } as hrApi.Employee],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.spyOn(perfApi, "listPerformanceSummaries").mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
  });

  it("draws the list header", async () => {
    renderAt(<PerformanceSummariesPage />);
    expect(await screen.findByText("Alice Smith")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("performance_summaries", ["employee_name", "finalized_at"])];
    renderAt(<PerformanceSummariesPage />);
    expect(await screen.findByText("Alice Smith")).toBeInTheDocument();
    await waitFor(() => expect(dataHeaders(["Action"])).toEqual(["Employee", "Finalised Date"]));
  });
});

const RUNNING: cycleApi.Cycle = {
  id: "cy1",
  name: "FY26 appraisal",
  kind: "appraisal",
  source: "template",
  template_id: "t1",
  start_date: "2025-04-01",
  end_date: "2026-03-31",
  note: null,
  guideline_document_url: null,
  applicability: [],
  salary_currency: null,
  default_hike_percent: null,
  periods: {},
  hike_push_at: null,
  hike_pushed_at: null,
  anonymity_allowed: true,
  rating_lock: true,
  config: {
    template_name: "Annual",
    modules: { self: true, multi_rater: false, manager: true, normalization: false, hike: false },
    sections: [],
    weights_enabled: false,
    weights: {},
    rating: { type: "stars", decimal_places: 0, allow_na: false, round_off: false, scale_max: "5", bands: [] },
    include_empty_modules: true,
    reviewer_levels: [{ level_order: 1, source: "reporting_to", depth: 1, requires_approval: true }],
    multi_rater: { selected_by: "employee_or_manager", min: 0, max: 5, can_view_self_appraisal: false, mode: "360", reach: "organization" },
    normalization_distribution: {},
    publish: { mode: "manual", outcomes: {} },
    hide_score: { appraisee: false, multi_rater: false, reviewer: false },
    min_comment_length: 0,
    hide_self_until_published: false,
  },
  state: "running",
  submitted_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-02T00:00:00Z",
  published_at: null,
  steps: [{ key: "basic", number: 1, title: "Basic details", completed: true, reason: null }],
  can_submit: false,
  submit_blocked_reason: null,
  population: 12,
  progress: { self_submitted: 0, multi_rater_submitted: 0, reviews_complete: 0, published: 0 },
};

const WAITING: cycleApi.FormView = {
  id: "f1",
  form_type: "manager",
  level_order: 1,
  status: "submitted",
  is_anonymous: false,
  author_name: "Mona Manager",
  submitted_at: "2026-02-01T00:00:00Z",
  overall_comment: null,
  score: "4.2",
  score_hidden: false,
  sections: [],
};

describe("Appraisal cycle approvals", () => {
  beforeEach(() => {
    signIn("hr_admin");
    vi.spyOn(cycleApi, "getCycle").mockResolvedValue(RUNNING);
    vi.spyOn(cycleApi, "fetchApprovals").mockResolvedValue([WAITING]);
  });

  async function openApprovals() {
    renderAt(<AppraisalCycleDetailPage />, "/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id");
    await userEvent.click(await screen.findByRole("tab", { name: "Approvals" }));
    expect(await screen.findByText("Mona Manager")).toBeInTheDocument();
  }

  it("draws the list header", async () => {
    await openApprovals();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
  });

  it("shows only the columns of my default view", async () => {
    stored = [myDefault("cycle_approvals", ["reviewer", "score"])];
    await openApprovals();
    await waitFor(() => expect(dataHeaders()).toEqual(["Reviewer", "Score"]));
  });
});
