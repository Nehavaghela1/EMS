import { render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ApprovalsPage } from "../pages/ApprovalsPage";
import * as platformApi from "../../platform/api";
import * as hrApi from "../../hr/api";
import type { ApprovalFlow, ApprovalForm } from "../../platform/api";
import type { Employee, GroupListItem } from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the grant level on the keys the page loads differs.
 * Adding, opening (to edit) and deleting a flow are platform.approvals configure company.
 */

type Level = "view" | "configure";

const FLOW: ApprovalFlow = {
  id: "f1",
  form: "leave",
  name: "Sales two step",
  group_id: "g1",
  group_name: "Sales",
  position: 1,
  turnaround_days: 2,
  escalate_after_days: 4,
  hr_can_always_decide: true,
  levels: [{ kind: "reporting_manager", role: null, employee_id: null }],
};

const FORMS: ApprovalForm[] = [
  {
    key: "leave",
    label: "Leave requests",
    description: "An employee asks for leave.",
    default_levels: [{ kind: "reporting_chain", role: null, employee_id: null }],
    flows: [FLOW],
  },
];

/** Controls that change flows; every one is absent for view and present for configure. */
const GATED: (RegExp | string)[] = [/add|create|edit|delete|save/i, "Sales two step"];

function signIn(level: Level) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: {
        "platform.approvals": { level, scope: "company", mode: "role" },
        "hr.groups": { level, scope: "company", mode: "role" },
        "hr.employees": { level, scope: "company", mode: "role" },
      },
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
    <MemoryRouter initialEntries={["/settings/approvals"]}>
      <ApprovalsPage />
    </MemoryRouter>,
  );
  const section = await screen.findByRole("region", { name: "Leave requests" });
  expect(within(section).getByText("Sales two step")).toBeInTheDocument();
}

describe("UI-01: ApprovalsPage draws only what platform.approvals allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(platformApi, "listApprovalForms").mockResolvedValue(FORMS);
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([
      { id: "g1", name: "Sales", description: null, match: "all", is_system: false, member_count: 4 },
    ] as GroupListItem[]);
    vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
      items: [{ id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "AC-1" } as Employee],
      page: 1,
      limit: 100,
      total: 1,
      pages: 1,
      has_next: false,
    });
  });

  it("A: view grant shows the flows with no change controls", async () => {
    await renderAs("view");
    for (const name of GATED) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("B: configure grant shows the change controls", async () => {
    await renderAs("configure");
    for (const name of GATED) expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
  });
});
