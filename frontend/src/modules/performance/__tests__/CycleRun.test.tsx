import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, AxiosHeaders } from "axios";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api/cycleRun";
import * as perfApi from "../api";
import * as ratersApi from "../api/raters";
import * as templateApi from "../templateApi";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { AppraisalFormPage } from "../pages/AppraisalFormPage";
import { AppraisalCycleDetailPage } from "../pages/AppraisalCycleDetailPage";
import { AppraisalCycleListPage } from "../pages/AppraisalCycleListPage";
import { MyReviewsPage } from "../pages/MyReviewsPage";
import { PerformanceCyclesPage } from "../pages/PerformanceCyclesPage";
import { TeamPerformancePage } from "../pages/TeamPerformancePage";

const freshClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

/** Package 10 screens. Only the network layer is mocked; every figure comes from it. */

function signIn(role: "hr_admin" | "manager" | "employee") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      role,
      company_id: "c",
      grants: defaultGrants(role),
      locale: { currency: "INR", number_locale: "en-IN" },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function refusal(message: string) {
  return new AxiosError("Unprocessable", "ERR_BAD_REQUEST", undefined, undefined, {
    status: 422,
    statusText: "Unprocessable",
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: { code: "validation_error", message, details: null, request_id: "r" } },
  });
}

const SECTIONS: api.FormSection[] = [
  {
    method: "competency",
    title: "Competencies",
    has_ratings: true,
    has_comments: true,
    ratings_mandatory: true,
    comments_mandatory: false,
    allow_na: true,
    items: [{ item_key: "c1", label: "Ownership", rating: null, is_na: false, comment: null }],
  },
  {
    method: "kra",
    title: "KRAs",
    has_ratings: false,
    has_comments: true,
    ratings_mandatory: false,
    comments_mandatory: false,
    allow_na: true,
    items: [{ item_key: "k1", label: "Ship the release", rating: null, is_na: false, comment: null }],
  },
];

function form(over: Partial<api.AppraisalForm> = {}): api.AppraisalForm {
  return {
    id: "f1",
    cycle_id: "cy1",
    cycle_name: "FY26 appraisal",
    employee_id: "e1",
    employee_name: "Asha Rao",
    form_type: "self",
    level_order: 0,
    status: "not_started",
    is_final_level: false,
    approval_required: false,
    deadline: "2026-12-31",
    locked: false,
    locked_reason: null,
    anonymity_allowed: false,
    may_override_band: false,
    band_names: [],
    final_band: null,
    is_anonymous: false,
    guideline_document_url: null,
    document_url: null,
    overall_comment: null,
    return_reason: null,
    rating_max: "5",
    rating_step: "1",
    min_comment_length: 0,
    score: null,
    score_hidden: false,
    sections: SECTIONS,
    self_appraisal: null,
    self_appraisal_hidden_reason: null,
    multi_rater_inputs: [],
    earlier_levels: [],
    summary: null,
    ...over,
  };
}

function renderAt(path: string, routePath: string, el: ReactElement) {
  render(
    <QueryClientProvider client={freshClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={routePath} element={el} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  signIn("employee");
});

describe("Self appraisal (screen 42)", () => {
  it("shows the modules in order, comment-only without a rating, and submits what was typed", async () => {
    vi.spyOn(api, "openForm").mockResolvedValue(form());
    const submit = vi.spyOn(api, "submitForm").mockResolvedValue(form({ status: "submitted", score: "4" }));
    renderAt("/performance/form/cy1/self/e1?level=0", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    const comp = await screen.findByRole("region", { name: "Competencies" });
    const kra = screen.getByRole("region", { name: "KRAs" });
    expect(within(kra).queryByLabelText(/Rating/)).toBeNull();
    expect(within(kra).getByText("Comments only")).toBeInTheDocument();
    await userEvent.type(within(comp).getByLabelText(/Rating/), "4");
    await userEvent.type(within(kra).getByLabelText("Comment"), "Done on time");
    await userEvent.click(screen.getByRole("button", { name: "Submit self appraisal" }));
    expect(submit).toHaveBeenCalledWith("cy1", "self", "e1", 0, {
      entries: [
        { method: "competency", item_key: "c1", rating: "4", is_na: false, comment: null },
        { method: "kra", item_key: "k1", rating: null, is_na: false, comment: "Done on time" },
      ],
      overall_comment: null,
      document_url: null,
      is_anonymous: false,
    });
    expect(await screen.findByText("Submitted.")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit self appraisal" })).toBeNull();
  });

  it("shows the server's refusal word for word and a locked form has no submit", async () => {
    vi.spyOn(api, "openForm").mockResolvedValue(form());
    vi.spyOn(api, "submitForm").mockRejectedValue(refusal("Rate every item in Competencies: Ownership has no rating."));
    renderAt("/performance/form/cy1/self/e1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Submit self appraisal" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ownership has no rating.");
  });

  it("a deadline that passed locks the form and offers an extension request", async () => {
    vi.spyOn(api, "openForm").mockResolvedValue(
      form({ locked: true, locked_reason: "The self appraisal period ended on 2026-11-30. Request an extension to continue." }),
    );
    const ask = vi.spyOn(api, "requestExtension").mockResolvedValue({ status: "requested" });
    renderAt("/performance/form/cy1/self/e1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    expect(await screen.findByText(/period ended on 2026-11-30/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit self appraisal" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Request an extension" }));
    expect(ask).toHaveBeenCalledWith("cy1");
  });
});

describe("Multi-rater form (screen 43)", () => {
  it("offers anonymity only when the admin allows it, and sends the rater's choice", async () => {
    vi.spyOn(api, "openForm").mockResolvedValue(form({ form_type: "multi_rater", anonymity_allowed: true }));
    const submit = vi.spyOn(api, "submitForm").mockResolvedValue(form({ form_type: "multi_rater", status: "submitted", is_anonymous: true }));
    renderAt("/performance/form/cy1/multi_rater/e1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    expect(await screen.findByText("Feedback for Asha Rao")).toBeInTheDocument();
    expect(screen.getByLabelText("Show my name")).toBeChecked();
    await userEvent.click(screen.getByLabelText(/Stay anonymous/));
    await userEvent.click(screen.getByRole("button", { name: "Share feedback" }));
    expect(submit.mock.calls[0][4].is_anonymous).toBe(true);
  });

  it("without the admin's permission there is no choice and the feedback is named", async () => {
    vi.spyOn(api, "openForm").mockResolvedValue(form({ form_type: "multi_rater", anonymity_allowed: false }));
    const submit = vi.spyOn(api, "submitForm").mockResolvedValue(form({ form_type: "multi_rater", status: "submitted" }));
    renderAt("/performance/form/cy1/multi_rater/e1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    await screen.findByText("Feedback for Asha Rao");
    expect(screen.queryByLabelText(/Stay anonymous/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Share feedback" }));
    expect(submit.mock.calls[0][4].is_anonymous).toBe(false);
  });
});

describe("Manager review (screen 33)", () => {
  it("shows the self appraisal, anonymous feedback without a name, earlier levels and the server's summary", async () => {
    signIn("manager");
    const view = (o: Partial<api.FormView>): api.FormView => ({
      id: "v",
      form_type: "multi_rater",
      level_order: 0,
      status: "submitted",
      is_anonymous: false,
      submitted_at: null,
      overall_comment: null,
      score: "3.00",
      score_hidden: false,
      sections: SECTIONS,
      ...o,
    });
    vi.spyOn(api, "openForm").mockResolvedValue(
      form({
        form_type: "manager",
        level_order: 2,
        is_final_level: true,
        approval_required: true,
        self_appraisal: view({ id: "s", form_type: "self", author_name: "Asha Rao", score: "4.00" }),
        multi_rater_inputs: [view({ id: "m1", is_anonymous: true }), view({ id: "m2", author_name: "Bilal Khan" })],
        earlier_levels: [view({ id: "l1", form_type: "manager", level_order: 1, author_name: "Mona Shah" })],
        summary: {
          score_hidden: false,
          modules: [
            { form_type: "self", level_order: 0, score: "4.00" },
            { form_type: "manager", level_order: 1, score: "3.50" },
          ],
          current_score: null,
          current_band: null,
        },
      }),
    );
    renderAt("/performance/form/cy1/manager/e1?level=2", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    expect(await screen.findByText("Review of Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("Self appraisal: 4.00")).toBeInTheDocument();
    expect(screen.getByText("Reviewer level 1: 3.50")).toBeInTheDocument();
    const feedback = screen.getByRole("region", { name: "Multi-rater feedback" });
    expect(within(feedback).getByText(/^Anonymous/)).toBeInTheDocument();
    expect(within(feedback).getByText(/^Bilal Khan/)).toBeInTheDocument();
    expect(screen.getByText(/^Level 1: Mona Shah/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit for approval" })).toBeInTheDocument();
  });

  it("the final reviewer of an unlocked cycle may pick the final rating, and it is sent", async () => {
    signIn("manager");
    vi.spyOn(api, "openForm").mockResolvedValue(
      form({
        form_type: "manager",
        level_order: 1,
        is_final_level: true,
        may_override_band: true,
        band_names: ["Low", "Good", "Top"],
        summary: { score_hidden: true, modules: [] },
      }),
    );
    const save = vi.spyOn(api, "saveForm").mockResolvedValue(form({ form_type: "manager", level_order: 1 }));
    renderAt("/performance/form/cy1/manager/e1?level=1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    await userEvent.selectOptions(await screen.findByLabelText("Final rating"), "Top");
    await userEvent.click(screen.getByRole("button", { name: "Save as draft" }));
    expect(save).toHaveBeenCalledWith("cy1", "manager", "e1", 1, expect.objectContaining({ final_band: "Top" }));
  });

  it("a locked cycle shows no final rating choice and says so", async () => {
    signIn("manager");
    vi.spyOn(api, "openForm").mockResolvedValue(
      form({ form_type: "manager", level_order: 1, is_final_level: true, summary: { score_hidden: true, modules: [] } }),
    );
    renderAt("/performance/form/cy1/manager/e1?level=1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    expect(await screen.findByText("The final rating is calculated from the score and locked for this cycle.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Final rating")).toBeNull();
  });

  it("a returned review shows why and can be submitted again", async () => {
    signIn("manager");
    vi.spyOn(api, "openForm").mockResolvedValue(
      form({ form_type: "manager", level_order: 1, status: "returned", return_reason: "Too generous", summary: { score_hidden: true, modules: [] } }),
    );
    renderAt("/performance/form/cy1/manager/e1?level=1", "/performance/form/:cycleId/:formType/:employeeId", <AppraisalFormPage />);
    expect(await screen.findByText("Returned to you to redo: Too generous")).toBeInTheDocument();
    expect(screen.getByText("Scores are hidden from reviewers in this cycle.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit review" })).toBeEnabled();
  });
});

const CYCLE: api.Cycle = {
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
    reviewer_levels: [{ level_order: 1, source: "reporting_to", depth: 1, requires_approval: false }],
    multi_rater: { selected_by: "employee_or_manager", min: 0, max: 5, can_view_self_appraisal: false, mode: "360", reach: "organization" },
    normalization_distribution: {},
    publish: { mode: "manual", outcomes: {} },
    hide_score: { appraisee: false, multi_rater: false, reviewer: false },
    min_comment_length: 0,
    hide_self_until_published: false,
  },
  state: "draft",
  submitted_at: null,
  started_at: null,
  published_at: null,
  steps: [
    { key: "basic", number: 1, title: "Basic details", completed: true, reason: null },
    { key: "periods", number: 8, title: "Period configuration", completed: false, reason: "The process period is required." },
  ],
  can_submit: false,
  submit_blocked_reason: "Step 8, Period configuration: The process period is required.",
  population: 12,
  progress: { self_submitted: 0, multi_rater_submitted: 0, reviews_complete: 0, published: 0 },
};

describe("Cycle wizard (screens 18, 19)", () => {
  it("uses the step gate: Submit waits for every step, with the server's reason", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue(CYCLE);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    expect(await screen.findByText("8. Period configuration")).toBeInTheDocument();
    expect(screen.getByText("The process period is required.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit cycle" })).toBeDisabled();
  });

  it("keeps Submit off when every step is ticked but the server still refuses", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue({
      ...CYCLE,
      steps: CYCLE.steps.map((s) => ({ ...s, completed: true, reason: null })),
      can_submit: false,
      submit_blocked_reason: "No employee matches the applicability criteria.",
    });
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    const button = await screen.findByRole("button", { name: "Submit cycle" });
    expect(button).toBeDisabled();
    expect(button.parentElement).toHaveAttribute("title", "No employee matches the applicability criteria.");
  });

  it("warns in plain words before Submit, then submits", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue({ ...CYCLE, can_submit: true, submit_blocked_reason: null, steps: CYCLE.steps.map((s) => ({ ...s, completed: true, reason: null })) });
    const submit = vi.spyOn(api, "submitCycle").mockResolvedValue({ ...CYCLE, state: "submitted", submitted_at: "2026-12-20T00:00:00Z" });
    vi.spyOn(api, "fetchRoster").mockResolvedValue([{ employee_id: "e1", employee_code: "E1", name: "Asha Rao", source: "criteria", excluded: false }]);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Submit cycle" }));
    expect(screen.getByText(/weightages, rating scale and bands, reviewer levels/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Submit" }));
    expect(submit).toHaveBeenCalledWith("cy1");
    expect(await screen.findByText("Asha Rao (E1)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start cycle" })).toBeInTheDocument();
  });

  it("says the next action only once every step is done (B3)", async () => {
    signIn("hr_admin");
    const NEXT = "All steps done — click Submit cycle, then Start cycle.";
    const get = vi.spyOn(api, "getCycle").mockResolvedValue(CYCLE);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    expect(await screen.findByText("8. Period configuration")).toBeInTheDocument();
    expect(screen.queryByText(NEXT)).not.toBeInTheDocument();
    cleanup();

    get.mockResolvedValue({ ...CYCLE, can_submit: true, submit_blocked_reason: null, steps: CYCLE.steps.map((s) => ({ ...s, completed: true, reason: null })) });
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    expect(await screen.findByText(NEXT)).toBeInTheDocument();
  });

  it("step 8's help text says only the process period is required when hike is off (B2)", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue(CYCLE);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByText("8. Period configuration"));
    expect(screen.getByText(/Only the process period is required\./)).toBeInTheDocument();
    expect(screen.queryByText(/hike push date and time are required/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Hike push date and time/)).not.toBeInTheDocument();
  });

  it("step 8's help text says the hike push date is also required when hike is on, and labels it (B2)", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue({
      ...CYCLE,
      config: { ...CYCLE.config, modules: { ...CYCLE.config.modules, hike: true } },
    });
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByText("8. Period configuration"));
    expect(screen.getByText(/The process period and the hike push date and time are required\./)).toBeInTheDocument();
    expect(screen.queryByText(/Only the process period is required/)).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Hike push date and time \(UTC\) \(required\)/)).toBeInTheDocument();
  });

  it("the hike step shows the budget the server computed as the percentage is typed", async () => {
    signIn("hr_admin");
    const hikeCycle: api.Cycle = {
      ...CYCLE,
      kind: "hike",
      config: { ...CYCLE.config, modules: { ...CYCLE.config.modules, hike: true } },
      steps: [{ key: "hike", number: 3, title: "Salary hike", completed: false, reason: "Enter the default hike percentage and the salary currency." }],
      salary_currency: "INR",
    };
    vi.spyOn(api, "getCycle").mockResolvedValue(hikeCycle);
    const budget = vi.spyOn(api, "fetchHikeBudget").mockResolvedValue({
      population: 2,
      without_salary: 0,
      total_salary: "933333.33",
      total_hike: "70000.00",
      total_after: "1003333.33",
      currency: "INR",
    });
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByText("3. Salary hike"));
    await userEvent.type(screen.getByLabelText("Default hike percentage"), "7.5");
    expect(await screen.findByText("INR 70000.00")).toBeInTheDocument();
    expect(screen.getByText("INR 1003333.33")).toBeInTheDocument();
    expect(budget).toHaveBeenLastCalledWith("cy1", "7.5");
  });
});

describe("Hikes tab: approval against the budget (package 25, finding 12)", () => {
  const RUNNING_HIKE: api.Cycle = {
    ...CYCLE,
    kind: "hike",
    config: { ...CYCLE.config, modules: { ...CYCLE.config.modules, hike: true } },
    salary_currency: "INR",
    default_hike_percent: "10",
    state: "running",
    submitted_at: "2026-01-01T00:00:00Z",
    started_at: "2026-01-02T00:00:00Z",
  };
  const HIKES: api.HikeRow[] = [
    { employee_id: "e1", name: "Asha", current_ctc: "600000.00", hike_percent: "12.00", new_ctc: "672000.00", status: "proposed", push_error: null },
    { employee_id: "e2", name: "Bilal", current_ctc: "400000.00", hike_percent: "8.00", new_ctc: "432000.00", status: "proposed", push_error: null },
  ];

  async function openHikes() {
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByRole("tab", { name: "Hikes" }));
  }

  it("over the budget: shows by how much, and approves only with a reason, which it sends", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue(RUNNING_HIKE);
    vi.spyOn(api, "fetchHikes").mockResolvedValue(HIKES);
    vi.spyOn(api, "fetchHikeBudgetStatus").mockResolvedValue({
      budget_set: true, budget: "100000.00", allocated: "104000.00", over_by: "4000.00", currency: "INR",
    });
    const approve = vi.spyOn(api, "approveHikes").mockResolvedValue(HIKES.map((h) => ({ ...h, status: "approved" })));
    await openHikes();
    expect(await screen.findByText(/Budget INR 100000.00 · Hikes give 104000.00 · 4000.00 over the budget/)).toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Approve 2 proposed over budget" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason for approving over the budget"), "Retention");
    await userEvent.click(button);
    expect(approve).toHaveBeenCalledWith("cy1", "Retention");
  });

  it("within the budget: approves with no reason", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue(RUNNING_HIKE);
    vi.spyOn(api, "fetchHikes").mockResolvedValue(HIKES);
    vi.spyOn(api, "fetchHikeBudgetStatus").mockResolvedValue({
      budget_set: true, budget: "110000.00", allocated: "104000.00", over_by: "0.00", currency: "INR",
    });
    const approve = vi.spyOn(api, "approveHikes").mockResolvedValue(HIKES);
    await openHikes();
    expect(await screen.findByText(/within the budget/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Reason for approving over the budget")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve 2 proposed" }));
    expect(approve).toHaveBeenCalledWith("cy1", undefined);
  });
});

describe("Cycle list (screen 17) and A0", () => {
  it("lists state and population, and creates a hike-only cycle", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "listCycles").mockResolvedValue([
      { id: "cy1", name: "FY26 appraisal", kind: "appraisal", state: "running", start_date: "2025-04-01", end_date: "2026-03-31", population: 12, progress: { self_submitted: 5, multi_rater_submitted: 0, reviews_complete: 2, published: 0 } },
    ]);
    vi.spyOn(templateApi, "listAppraisalTemplates").mockResolvedValue([]);
    vi.spyOn(perfApi, "getPerformanceReport").mockRejectedValue(new Error("no grant"));
    const create = vi.spyOn(api, "createCycle").mockResolvedValue({ ...CYCLE, id: "new" });
    renderAt("/performance/appraisal-cycles", "/performance/appraisal-cycles", <AppraisalCycleListPage />);
    expect(await screen.findByText("5 self · 2 reviewed · 0 published")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add cycle" }));
    await userEvent.click(screen.getByLabelText(/Salary hike only/));
    await userEvent.type(screen.getByLabelText("Cycle name"), "Mid-year hike");
    await userEvent.type(screen.getByLabelText("Period being evaluated, from"), "2026-04-01");
    await userEvent.type(screen.getByLabelText("to"), "2026-09-30");
    await userEvent.click(screen.getByRole("button", { name: "Create and set up" }));
    expect(create).toHaveBeenCalledWith({
      name: "Mid-year hike",
      kind: "hike",
      template_id: null,
      start_date: "2026-04-01",
      end_date: "2026-09-30",
    });
  });
});

const LIST_ROWS: api.CycleListItem[] = [
  { id: "cy1", name: "FY26 appraisal", kind: "appraisal", state: "running", start_date: "2025-04-01", end_date: "2026-03-31", population: 12, progress: { self_submitted: 5, multi_rater_submitted: 0, reviews_complete: 2, published: 0 } },
  { id: "cy2", name: "FY25 appraisal", kind: "appraisal", state: "closed", start_date: "2024-04-01", end_date: "2025-03-31", population: 10, progress: { self_submitted: 10, multi_rater_submitted: 0, reviews_complete: 10, published: 10 } },
];

const OLD_CYCLE: perfApi.PerformanceCycle = {
  id: "cy1",
  name: "FY26 appraisal",
  cycle_type: "annual",
  start_date: "2025-04-01",
  end_date: "2026-03-31",
  status: "active",
  self_review_deadline: null,
  manager_review_deadline: null,
  created_at: "2025-03-01T00:00:00Z",
};

function page<T>(items: T[], has_next = false) {
  return { items, total: items.length, page: 1, limit: 100, pages: 1, has_next };
}

describe("Moved from the old /performance cycle list (dedupe branch)", () => {
  it("?template_id= shows only that template's cycles, read from the server, with a way back to all", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "listCycles").mockResolvedValue(LIST_ROWS);
    vi.spyOn(perfApi, "getPerformanceReport").mockRejectedValue(new Error("no grant"));
    const byTemplate = vi.spyOn(perfApi, "listPerformanceCycles").mockResolvedValue(page([OLD_CYCLE]));
    renderAt("/performance/appraisal-cycles?template_id=tpl-9", "/performance/appraisal-cycles", <AppraisalCycleListPage />);
    expect(await screen.findByText("FY26 appraisal")).toBeInTheDocument();
    expect(screen.queryByText("FY25 appraisal")).not.toBeInTheDocument();
    expect(byTemplate).toHaveBeenCalledWith(undefined, 1, 100, "tpl-9");
    expect(screen.getByText(/Showing the cycles that use one appraisal template/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show all cycles" })).toHaveAttribute("href", "/performance/appraisal-cycles");
  });

  it("without ?template_id= every cycle is listed and the template lookup is not asked", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "listCycles").mockResolvedValue(LIST_ROWS);
    vi.spyOn(perfApi, "getPerformanceReport").mockRejectedValue(new Error("no grant"));
    const byTemplate = vi.spyOn(perfApi, "listPerformanceCycles");
    renderAt("/performance/appraisal-cycles", "/performance/appraisal-cycles", <AppraisalCycleListPage />);
    expect(await screen.findByText("FY26 appraisal")).toBeInTheDocument();
    expect(screen.getByText("FY25 appraisal")).toBeInTheDocument();
    expect(byTemplate).not.toHaveBeenCalled();
  });

  it("shows the server's report card and its figures filter the list", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "listCycles").mockResolvedValue(LIST_ROWS);
    vi.spyOn(perfApi, "getPerformanceReport").mockResolvedValue({
      active_cycle: OLD_CYCLE,
      total_employees: 50,
      completed_reviews: 35,
      completion_rate_percent: "70.00",
      rating_distribution: {},
    });
    renderAt("/performance/appraisal-cycles", "/performance/appraisal-cycles", <AppraisalCycleListPage />);
    expect(await screen.findByText("Active cycle: FY26 appraisal")).toBeInTheDocument();
    expect(screen.getByText("50 employees")).toBeInTheDocument();
    expect(screen.getByText("70.00%")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Completion rate/ }));
    expect(screen.queryByRole("link", { name: "FY26 appraisal" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "FY25 appraisal" })).toBeInTheDocument();
  });

  it("a running cycle can be closed by HR after a warning, through the same call as before", async () => {
    signIn("hr_admin");
    const running: api.Cycle = { ...CYCLE, state: "running", submitted_at: "2026-01-01T00:00:00Z", started_at: "2026-01-02T00:00:00Z" };
    vi.spyOn(api, "getCycle").mockResolvedValueOnce(running).mockResolvedValueOnce({ ...running, state: "closed" });
    const close = vi.spyOn(perfApi, "updatePerformanceCycle").mockResolvedValue({ ...OLD_CYCLE, status: "closed" });
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Close cycle" }));
    expect(screen.getByText("A closed cycle cannot be reopened or edited.")).toBeInTheDocument();
    expect(close).not.toHaveBeenCalled();
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close cycle" }));
    expect(close).toHaveBeenCalledWith("cy1", "closed");
    expect(await screen.findByText(/Closed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close cycle" })).not.toBeInTheDocument();
  });

  it("a draft cycle has no Close, and without configure on cycles there is no Close either", async () => {
    signIn("hr_admin");
    vi.spyOn(api, "getCycle").mockResolvedValue(CYCLE);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    expect(await screen.findByText("8. Period configuration")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close cycle" })).not.toBeInTheDocument();
  });

  it("a manager (view on cycles, team) sees a running cycle with no Close", async () => {
    signIn("manager");
    vi.spyOn(api, "getCycle").mockResolvedValue({ ...CYCLE, state: "running", started_at: "2026-01-02T00:00:00Z" });
    vi.spyOn(api, "fetchMonitor").mockResolvedValue({} as api.Monitor);
    renderAt("/performance/appraisal-cycles/cy1", "/performance/appraisal-cycles/:id", <AppraisalCycleDetailPage />);
    expect(await screen.findByText(CYCLE.name)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Close cycle" })).not.toBeInTheDocument();
  });

  it("an old /performance?template_id= link lands on the new list's template filter", async () => {
    signIn("hr_admin");
    render(
      <MemoryRouter initialEntries={["/performance?template_id=tpl-9"]}>
        <Routes>
          <Route path="/performance" element={<PerformanceCyclesPage />} />
          <Route path="/performance/appraisal-cycles" element={<p>new list</p>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText("new list")).toBeInTheDocument();
  });
});

describe("My reviews (screen 32) and the team dashboard (screen 31)", () => {
  it("lists exactly what I owe, and offers rater choice only where I may choose", async () => {
    vi.spyOn(api, "fetchMyReviews").mockResolvedValue([
      { cycle_id: "cy1", cycle_name: "FY26", employee_id: "me", employee_name: "Me Self", form_type: "self", level_order: 0, deadline: "2026-12-31", status: "draft", locked: false, can_choose_raters: true },
      { cycle_id: "cy1", cycle_name: "FY26", employee_id: "e2", employee_name: "Bilal Khan", form_type: "multi_rater", level_order: 0, deadline: null, status: "not_started", locked: false, can_choose_raters: false },
    ]);
    vi.spyOn(ratersApi, "listRaters").mockResolvedValue([]);
    vi.spyOn(ratersApi, "listRaterTypes").mockResolvedValue([{ id: "rt", name: "Peers" }]);
    renderAt("/performance/my-reviews", "/performance/my-reviews", <MyReviewsPage />);
    expect(await screen.findByText("Bilal Khan")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Choose raters" })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Share feedback" })).toHaveAttribute("href", "/performance/form/cy1/multi_rater/e2?level=0");
    expect(screen.getByText("Process period")).toBeInTheDocument();
  });

  it("shows the team's counts with zero as zero, the spread, and opens my level's form", async () => {
    signIn("manager");
    vi.spyOn(api, "fetchTeamDashboard").mockResolvedValue({
      cycle_id: "cy1",
      cycle_name: "FY26",
      cycles: [{ id: "cy1", name: "FY26", state: "running" }],
      team_size: 2,
      progress: { self_submitted: 0, multi_rater_in: 0, reviews_i_owe: 1, published: 0 },
      waiting_on_me: { reviews: 1, multi_rater_selections: 0, hikes: 0, approvals: 0 },
      overdue: [{ employee_id: "e2", name: "Bilal Khan", activity: "Self appraisal", deadline: "2026-11-30", extension_requested: true }],
      spread: [
        { band: "Low", count: 0 },
        { band: "Top", count: 1 },
      ],
      strip: [
        { employee_id: "e1", name: "Asha Rao", self_status: "submitted", multi_rater_in: 1, multi_rater_total: 2, my_review_status: "submitted", final_score: null, band_name: null, my_level: 2 },
      ],
    });
    renderAt("/performance/team", "/performance/team", <TeamPerformancePage />);
    expect(await screen.findByText("Reviews to write: 1")).toBeInTheDocument();
    expect(screen.getByText("Hikes proposed by others to check: 0")).toBeInTheDocument();
    const spread = screen.getByRole("list", { name: "Rating spread" });
    expect(within(spread).getByText("Low").nextSibling?.nextSibling).toHaveTextContent("0");
    expect(screen.getByText("Requested")).toBeInTheDocument();
    expect(screen.getByText("1 of 2")).toBeInTheDocument();
    expect(screen.getByText("Not published")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open review" })).toHaveAttribute("href", "/performance/form/cy1/manager/e1?level=2");
    // Only a first-level reviewer chooses raters.
    expect(screen.queryByRole("button", { name: "Raters" })).toBeNull();
  });
});
