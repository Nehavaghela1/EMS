import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { TeamGoalsPage } from "../pages/TeamGoalsPage";
import * as api from "../api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";

const freshClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role (manager); only the grant level differs. Setting, editing and
 * progress go through POST /performance/goals, PUT /performance/goals/{id} and
 * PUT /performance/goals/{id}/progress (performance.goals operate); approve and reject
 * through POST /performance/goals/{id}/approve|reject (performance.goals operate team).
 */

vi.mock("../api");
vi.mock("../../hr/api");

type Level = "view" | "configure";

/** Every key the page loads. */
const KEYS = ["hr.employees", "performance.cycles", "performance.goals", "performance.pips"];

const CYCLE: api.PerformanceCycle = {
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

const GOALS: api.PerformanceGoal[] = [
  {
    id: "goal-1",
    employee_id: "emp-1",
    cycle_id: "cycle-1",
    title: "Ship the billing engine",
    description: "Core deliverable",
    weightage: "40.00",
    target_value: "100%",
    status: "in_progress",
    approval_status: "approved",
    self_rating: null,
    self_comments: null,
    progress: 30,
    created_at: "2026-10-02T00:00:00Z",
  },
  {
    id: "goal-2",
    employee_id: "emp-1",
    cycle_id: "cycle-1",
    title: "Mentor two juniors",
    description: null,
    weightage: "20.00",
    target_value: null,
    status: "draft",
    approval_status: "pending_approval",
    self_rating: null,
    self_comments: null,
    created_at: "2026-10-03T00:00:00Z",
  },
];

const EMPLOYEES = [
  { id: "emp-1", employee_code: "EMP-001", first_name: "John", last_name: "Doe", position: "Engineer" },
] as hrApi.Employee[];

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-mgr",
      email: "manager@acme.test",
      role: "manager",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: Object.fromEntries(KEYS.map((k) => [k, { level, scope: "team", mode: "role" }])),
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

async function renderAs(level: Level) {
  signIn(level);
  render(
    <QueryClientProvider client={freshClient()}>
      <ToastProvider>
      <TeamGoalsPage />
    </ToastProvider>
      </QueryClientProvider>,
  );
  expect(await screen.findByText("Ship the billing engine")).toBeInTheDocument();
  expect(screen.getByText("Mentor two juniors")).toBeInTheDocument();
  // Double-clicking a goal row is how a goal is edited; it may open the edit form.
  fireEvent.doubleClick(screen.getByText("Ship the billing engine"));
}

/** Controls that change goals; every one is absent for view and present for configure. */
const GATED_BUTTONS: RegExp[] = [/add goals/i, /^approve$/i, /^reject$/i, /^save$/i];
const GATED_INPUTS: string[] = ["Progress for Ship the billing engine", "Progress for Mentor two juniors"];

describe("UI-01: TeamGoalsPage draws only what performance.goals allows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(hrApi.listEmployees).mockResolvedValue({
      items: EMPLOYEES,
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
      has_next: false,
    });
    vi.mocked(api.listPerformanceCycles).mockResolvedValue({
      items: [CYCLE],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    });
    vi.mocked(api.listPerformanceGoals).mockResolvedValue(GOALS);
    vi.mocked(api.getActivePIP).mockResolvedValue(null);
  });

  it("A: a view grant shows the goals read-only, with no action control at all", async () => {
    await renderAs("view");
    expect(screen.queryByRole("button", { name: /add|create|edit|delete|save|approve|reject/i })).toBeNull();
    for (const name of GATED_BUTTONS) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    for (const label of GATED_INPUTS) {
      expect(screen.queryByLabelText(label)).toBeNull();
    }
  });

  it("B: a configure grant draws every action control", async () => {
    await renderAs("configure");
    for (const name of GATED_BUTTONS) {
      expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
    }
    for (const label of GATED_INPUTS) {
      expect(screen.getByLabelText(label)).toBeInTheDocument();
    }
  });
});
