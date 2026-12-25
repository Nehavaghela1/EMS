import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, AxiosHeaders } from "axios";
import { AppraisalTemplatesPage } from "../pages/AppraisalTemplatesPage";
import * as api from "../templateApi";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * Package 4: the appraisal template list and its 7-step wizard. Only the network
 * layer is mocked; the page and wizard are the real ones.
 */

vi.mock("../templateApi", async (importOriginal) => {
  const real = await importOriginal<typeof api>();
  return {
    ...real,
    listAppraisalTemplates: vi.fn(),
    getAppraisalTemplate: vi.fn(),
    getTemplateSections: vi.fn(),
    getReviewerLevels: vi.fn(),
    getRatingBands: vi.fn(),
    getTemplateWeights: vi.fn(),
    createAppraisalTemplate: vi.fn(),
    updateAppraisalTemplate: vi.fn(),
    saveTemplateSections: vi.fn(),
    saveReviewerLevels: vi.fn(),
    saveRatingBands: vi.fn(),
    saveTemplateWeights: vi.fn(),
    duplicateAppraisalTemplate: vi.fn(),
    deleteAppraisalTemplate: vi.fn(),
    listMultiRaterTypes: vi.fn(),
    createMultiRaterType: vi.fn(),
  };
});

type Level = "view" | "configure";

const TEMPLATE: api.AppraisalTemplate = {
  id: "t-1",
  company_id: "c1",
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

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-hr",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: { "performance.cycles": { level, scope: "company", mode: "role" } },
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage(level: Level) {
  signIn(level);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AppraisalTemplatesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function refusal(message: string, field: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("refused", "ERR_BAD_REQUEST", undefined, undefined, {
    status: 422,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "app_error", message, details: { field }, request_id: "r1" } },
  });
}

function steps() {
  return within(screen.getByRole("list", { name: "Wizard steps" }))
    .getAllByRole("button")
    .map((b) => b.textContent);
}

describe("Package 4: appraisal templates", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listAppraisalTemplates).mockResolvedValue([TEMPLATE]);
    vi.mocked(api.getAppraisalTemplate).mockResolvedValue(TEMPLATE);
    vi.mocked(api.getTemplateSections).mockResolvedValue([]);
    vi.mocked(api.getReviewerLevels).mockResolvedValue([]);
    vi.mocked(api.getRatingBands).mockResolvedValue([]);
    vi.mocked(api.getTemplateWeights).mockResolvedValue([]);
    vi.mocked(api.listMultiRaterTypes).mockResolvedValue([]);
  });

  it("lists name, review types and a clickable cycle count", async () => {
    renderPage("configure");
    expect(await screen.findByRole("button", { name: "Annual with hike" })).toBeInTheDocument();
    expect(screen.getByText("Self, Manager")).toBeInTheDocument();
    const count = screen.getByRole("link", { name: "2 cycle(s) use Annual with hike" });
    expect(count).toHaveAttribute("href", "/performance/appraisal-cycles?template_id=t-1");
  });

  it("12: steps 3 and 6 are absent from the stepper until switched on", async () => {
    const user = userEvent.setup();
    renderPage("configure");
    await user.click(await screen.findByRole("button", { name: "New template" }));

    expect(steps()).toEqual([
      "1. Basic details",
      "2. Self appraisal",
      "3. Manager review",
      "4. Ratings",
      "5. Publish configuration",
    ]);
    expect(screen.queryByRole("button", { name: /Multi-rater$/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("switch", { name: "Include multi-rater review" }));
    await user.click(screen.getByRole("switch", { name: "Run normalization afterwards" }));
    expect(steps()).toEqual([
      "1. Basic details",
      "2. Self appraisal",
      "3. Multi-rater",
      "4. Manager review",
      "5. Ratings",
      "6. Normalization",
      "7. Publish configuration",
    ]);
  });

  it("13: a server validation error renders beside its field, on its step", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createAppraisalTemplate).mockRejectedValue(
      refusal("The minimum number of raters (5) cannot be more than the maximum (3).", "multi_rater_min"),
    );
    renderPage("configure");
    await user.click(await screen.findByRole("button", { name: "New template" }));
    await user.type(screen.getByLabelText(/Template name/), "Yearly");
    await user.click(screen.getByRole("switch", { name: "Include multi-rater review" }));
    await user.click(screen.getByRole("button", { name: "6. Publish configuration" }));
    await user.click(screen.getByRole("button", { name: "Save template" }));

    const input = await screen.findByLabelText("Minimum raters");
    // The FormRow that holds the input also holds the message.
    const row = input.closest("div.flex-1") as HTMLElement;
    expect(within(row).getByRole("alert")).toHaveTextContent("minimum number of raters (5)");
    expect(screen.getByRole("button", { name: "3. Multi-rater" })).toHaveAttribute("aria-current", "step");
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("14: with a view grant, Save, Delete, Duplicate and New are absent", async () => {
    const user = userEvent.setup();
    renderPage("view");
    await user.click(await screen.findByRole("button", { name: "Annual with hike" }));
    await user.click(await screen.findByRole("button", { name: /Publish configuration/ }));

    expect(screen.queryByRole("button", { name: "Save template" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Duplicate" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New template" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add reviewer level" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add band" })).not.toBeInTheDocument();
  });

  it("14 (pair): the same page with a configure grant shows Save and Duplicate", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAppraisalTemplates).mockResolvedValue([{ ...TEMPLATE, cycle_count: 0 }]);
    vi.mocked(api.getAppraisalTemplate).mockResolvedValue({ ...TEMPLATE, cycle_count: 0 });
    renderPage("configure");
    expect(await screen.findByRole("button", { name: "Duplicate" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete" })).toBeInTheDocument();
    // No cycle uses it: the count is plain text, not a link to an empty list.
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Annual with hike" }));
    await user.click(await screen.findByRole("button", { name: /Publish configuration/ }));
    expect(screen.getByRole("button", { name: "Save template" })).toBeInTheDocument();
  });
});
