import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PerformanceSettingsPage } from "../pages/PerformanceSettingsPage";
import * as perfApi from "../../performance/api";
import * as AuthContextModule from "../../../app/auth-context";
import type { CycleConfig, PerformanceCycle, PerformanceQuestion } from "../../performance/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Work prompt 26: Settings, Performance. */

function signIn(role: AuthContextModule.UserRole) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      grants: defaultGrants(role),
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  } as unknown as ReturnType<typeof AuthContextModule.useAuth>);
}

function q(id: string, text: string, extra: Partial<PerformanceQuestion> = {}): PerformanceQuestion {
  return {
    id,
    root_id: id,
    version: 1,
    text,
    competency: "Delivery",
    answer_type: "rating",
    applies_to: "both",
    display_order: 1,
    is_active: true,
    ...extra,
  };
}

const BANK = [
  q("q1", "Delivers on time."),
  q("q2", "Shares knowledge.", { competency: "Collaboration" }),
  q("q3", "Handles disagreement.", { competency: "Collaboration", is_active: false }),
];

const CYCLE: PerformanceCycle = {
  id: "cy1",
  name: "FY27",
  cycle_type: "annual",
  start_date: "2027-04-01",
  end_date: "2028-03-31",
  status: "draft",
  self_review_deadline: null,
  manager_review_deadline: null,
  created_at: "2026-12-01T00:00:00Z",
};

function config(extra: Partial<CycleConfig> = {}): CycleConfig {
  return {
    cycle_id: "cy1",
    status: "draft",
    cycle_type: "annual",
    rating_scale: "one_to_five",
    rating_labels: ["Poor", "Fair", "Good", "Great", "Superb"],
    self_review_enabled: true,
    reviewers: "both",
    min_service_months: 0,
    section_weightages: { Goals: 70, Competencies: 30 },
    weightage_total: 100,
    questions: [BANK[0], BANK[1]],
    ...extra,
  };
}

function mockNetwork(cfg: CycleConfig = config()) {
  vi.spyOn(perfApi, "listPerformanceCycles").mockResolvedValue({
    items: [CYCLE],
    total: 1,
    page: 1,
    limit: 100,
    pages: 1,
    has_next: false,
  } as unknown as Awaited<ReturnType<typeof perfApi.listPerformanceCycles>>);
  vi.spyOn(perfApi, "listPerformanceQuestions").mockResolvedValue(BANK);
  vi.spyOn(perfApi, "getCycleConfig").mockResolvedValue(cfg);
}

function renderPage() {
  render(
    <MemoryRouter>
      <PerformanceSettingsPage />
    </MemoryRouter>,
  );
}

describe("work prompt 26 performance settings", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("shows the bank as a pre-ticked list with + Write my own after it", async () => {
    signIn("owner");
    mockNetwork();
    const create = vi.spyOn(perfApi, "createPerformanceQuestion").mockResolvedValue(q("q4", "Mentors others."));
    renderPage();
    const list = await screen.findByRole("list", { name: "Question bank" });
    expect(within(list).getByRole("checkbox", { name: "Use Delivers on time." })).toBeChecked();
    expect(within(list).getByRole("checkbox", { name: "Use Handles disagreement." })).not.toBeChecked();

    const add = screen.getByRole("button", { name: "+ Write my own" });
    // The add control sits after the list, not before it.
    expect(list.compareDocumentPosition(add) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await userEvent.type(screen.getByRole("textbox", { name: "Your question" }), "Mentors others.");
    await userEvent.type(screen.getByRole("combobox", { name: "Competency" }), "Leadership");
    await userEvent.click(add);
    expect(create).toHaveBeenCalledWith({
      text: "Mentors others.",
      competency: "Leadership",
      answer_type: "rating",
      applies_to: "both",
    });
  });

  it("flags the weightage total as the owner types, before any save", async () => {
    signIn("owner");
    mockNetwork();
    const save = vi.spyOn(perfApi, "updateCycleConfig");
    renderPage();
    const goals = await screen.findByRole("spinbutton", { name: "Goals weightage" });
    expect(screen.getByRole("status")).toHaveTextContent("Total 100%");
    await userEvent.clear(goals);
    await userEvent.type(goals, "60");
    expect(screen.getByRole("status")).toHaveTextContent("Total 90% — must total 100 before the cycle can open");
    expect(save).not.toHaveBeenCalled();
  });

  it("draws the rating scale and saves a label edited in place", async () => {
    signIn("owner");
    mockNetwork();
    const save = vi.spyOn(perfApi, "updateCycleConfig").mockResolvedValue(config());
    renderPage();
    const points = await screen.findByRole("list", { name: "Rating points" });
    expect(within(points).getAllByRole("listitem")).toHaveLength(5);
    const third = screen.getByRole("textbox", { name: "Label for point 3" });
    await userEvent.clear(third);
    await userEvent.type(third, "Solid");
    await userEvent.click(screen.getByRole("button", { name: "Save cycle settings" }));
    expect(save).toHaveBeenCalledWith(
      "cy1",
      expect.objectContaining({
        rating_labels: ["Poor", "Fair", "Solid", "Great", "Superb"],
        section_weightages: { Goals: 70, Competencies: 30 },
        question_ids: ["q1", "q2"],
      }),
    );
  });

  it("an opened cycle's settings are read-only", async () => {
    signIn("owner");
    mockNetwork(config({ status: "active" }));
    renderPage();
    expect(await screen.findByText("This cycle has opened, so its settings are fixed.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Label for point 1" })).toBeDisabled();
    expect(screen.getByRole("spinbutton", { name: "Goals weightage" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save cycle settings" })).not.toBeInTheDocument();
  });

  it("someone who cannot configure sees the bank but cannot change it", async () => {
    signIn("employee");
    mockNetwork();
    renderPage();
    const box = await screen.findByRole("checkbox", { name: "Use Delivers on time." });
    expect(box).toBeDisabled();
    expect(screen.queryByRole("button", { name: "+ Write my own" })).not.toBeInTheDocument();
  });
});
