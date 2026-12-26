import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { ApprovalsPage } from "../pages/ApprovalsPage";
import * as platformApi from "../../platform/api";
import * as hrApi from "../../hr/api";
import type { ApprovalFlow, ApprovalForm } from "../../platform/api";
import type { Employee, GroupListItem } from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

type Grants = NonNullable<AuthContextModule.CurrentUser["grants"]>;

/** The signed-in person: the owner (every grant) unless a role and grants are given. */
function signIn(role: "owner" | "hr_admin" = "owner", grants: Grants = {}) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "hr@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants,
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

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
  levels: [
    { kind: "reporting_manager", role: null, employee_id: null },
    { kind: "employee", role: null, employee_id: "e1", employee_name: "Asha Rao" },
  ],
};

function forms(flows: ApprovalFlow[] = []): ApprovalForm[] {
  return [
    {
      key: "leave",
      label: "Leave requests",
      description: "An employee asks for leave.",
      default_levels: [{ kind: "reporting_chain", role: null, employee_id: null }],
      flows,
    },
  ];
}

const page = <T,>(items: T[]) => ({ items, page: 1, limit: 100, total: items.length, pages: 1, has_next: false });

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/approvals"]}>
      <ApprovalsPage />
    </MemoryRouter>,
  );
}

describe("Package 4.2: ApprovalsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // Package 25 phase 3: the page also lists approval hand-overs.
    vi.spyOn(platformApi, "listCompanyDelegations").mockResolvedValue([]);
    signIn();
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([
      { id: "g1", name: "Sales", description: null, match: "all", is_system: false, member_count: 4 },
    ] as GroupListItem[]);
    vi.spyOn(hrApi, "listEmployees").mockResolvedValue(
      page([{ id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "AC-1" } as Employee]),
    );
  });

  it("shows each form with its flows in order and the shipped default last", async () => {
    vi.spyOn(platformApi, "listApprovalForms").mockResolvedValue(forms([FLOW]));
    renderPage();

    const section = await screen.findByRole("region", { name: "Leave requests" });
    const rows = within(section).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Sales two step");
    expect(rows[0]).toHaveTextContent("Sales");
    expect(rows[0]).toHaveTextContent("Direct reporting manager → A named person: Asha Rao");
    expect(rows[1]).toHaveTextContent("Default");
    expect(rows[1]).toHaveTextContent("Any manager up the reporting chain; HR can always decide");
  });

  it("creates a two-level flow for a group with a reminder", async () => {
    vi.spyOn(platformApi, "listApprovalForms").mockResolvedValue(forms());
    const create = vi.spyOn(platformApi, "createApprovalFlow").mockResolvedValue(FLOW);
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Add flow to Leave requests" }));
    await user.type(screen.getByLabelText("Name"), "Sales two step");
    await user.selectOptions(screen.getByLabelText("Applies to"), "g1");
    await user.click(screen.getByRole("button", { name: "Add level" }));
    await user.selectOptions(screen.getByLabelText("Level 2 approver"), "employee");
    await user.selectOptions(screen.getByLabelText("Level 2 person"), "e1");
    await user.type(screen.getByLabelText("Remind after (days)"), "2");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(create).toHaveBeenCalledWith({
      form: "leave",
      name: "Sales two step",
      group_id: "g1",
      position: 0,
      turnaround_days: 2,
      escalate_after_days: null,
      hr_can_always_decide: true,
      levels: [
        { kind: "reporting_manager", role: null, employee_id: null },
        { kind: "employee", role: null, employee_id: "e1" },
      ],
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Approval flow saved.");
  });

  it("edits an existing flow and can turn off HR's override", async () => {
    vi.spyOn(platformApi, "listApprovalForms").mockResolvedValue(forms([FLOW]));
    const update = vi.spyOn(platformApi, "updateApprovalFlow").mockResolvedValue(FLOW);
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Sales two step" }));
    await user.click(screen.getByLabelText("HR can always decide, at any level"));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(update).toHaveBeenCalledWith("f1", expect.objectContaining({ hr_can_always_decide: false }));
  });

  it("shows the server's refusal", async () => {
    vi.spyOn(platformApi, "listApprovalForms").mockResolvedValue(forms());
    const refusal = new AxiosError("Unprocessable", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 422,
      statusText: "Unprocessable",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: { error: { code: "validation_error", message: "Escalation must come on or after the reminder.", details: null, request_id: "r" } },
    });
    vi.spyOn(platformApi, "createApprovalFlow").mockRejectedValue(refusal);
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Add flow to Leave requests" }));
    await user.type(screen.getByLabelText("Name"), "Bad");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Escalation must come on or after the reminder.");
  });
});
