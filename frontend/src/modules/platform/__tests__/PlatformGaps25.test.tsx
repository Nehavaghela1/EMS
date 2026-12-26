import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalInboxPage } from "../pages/ApprovalInboxPage";
import { DelegationsCard } from "../components/DelegationsCard";
import { CompanyDelegationsCard } from "../components/CompanyDelegationsCard";
import * as platformApi from "../api";
import type { ApprovalInboxItem, Delegation } from "../api";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

// Package 25 phase 3, platform (finding 25): approval delegation (SETTINGS_SPEC S41).
// Only the network is mocked; who may act is proven by the backend tests.

const ME = "emp-me";

function signIn() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "boss@acme.test",
      role: "manager",
      company_id: "c",
      grants: {},
      employee: { id: ME },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function delegation(over: Partial<Delegation> = {}): Delegation {
  return {
    id: "d1",
    delegator_id: ME,
    delegator_name: "Ravi Shah",
    delegate_id: "emp-2",
    delegate_name: "Meera Iyer",
    approval_type: "leave",
    approval_label: "Leave requests",
    start_date: "2026-12-28",
    end_date: "2026-12-31",
    ended_early_at: null,
    state: "active",
    created_at: "2026-12-26T00:00:00Z",
    ...over,
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
  signIn();
});

describe("Approvals inbox", () => {
  it("marks what a colleague handed over", async () => {
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
    vi.spyOn(platformApi, "listMyDelegations").mockResolvedValue([]);
    const item: ApprovalInboxItem = {
      id: "r1",
      form: "leave",
      form_label: "Leave requests",
      on_behalf_of: "Ravi Shah",
      entity_id: "l1",
      requester_employee_id: "e1",
      requester_name: "Asha Rao",
      requester_code: "AC-1",
      summary: "Leave 2026-12-29 to 2026-12-30",
      level: 1,
      level_count: 1,
      created_at: "2026-12-26T00:00:00Z",
    };
    vi.spyOn(platformApi, "getApprovalInbox").mockResolvedValue([item]);
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ApprovalInboxPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Leave 2026-12-29 to 2026-12-30")).toBeInTheDocument();
    expect(screen.getByText("On behalf of Ravi Shah")).toBeInTheDocument();
  });
});

describe("While you're away", () => {
  it("hands approvals to a colleague found by name", async () => {
    vi.spyOn(platformApi, "listMyDelegations").mockResolvedValue([]);
    vi.spyOn(platformApi, "globalSearch").mockResolvedValue({
      query: "mee",
      total_results: 2,
      results: [
        { id: "emp-2", type: "employee", title: "Meera Iyer", subtitle: "Sales", url: null },
        { id: "p1", type: "project", title: "Meerut rollout", url: null },
      ],
    });
    const create = vi.spyOn(platformApi, "createDelegation").mockResolvedValue(delegation());
    const user = userEvent.setup();
    render(<DelegationsCard />);

    expect(await screen.findByText(/have not handed over any approvals/)).toBeInTheDocument();
    await user.type(screen.getByPlaceholderText("Type a name"), "mee");
    const found = await screen.findByRole("list", { name: "People found" });
    expect(within(found).queryByText("Meerut rollout")).toBeNull();
    await user.click(within(found).getByRole("button", { name: /Meera Iyer/ }));
    await user.selectOptions(screen.getByLabelText("Which approvals"), "leave");
    await user.click(screen.getByRole("button", { name: "Hand over" }));

    await waitFor(() =>
      expect(create).toHaveBeenCalledWith(expect.objectContaining({ delegate_id: "emp-2", approval_type: "leave" })),
    );
    expect(await screen.findByRole("status")).toHaveTextContent("Your approvals go to Meera Iyer");
  });

  it("asks who before sending anything", async () => {
    vi.spyOn(platformApi, "listMyDelegations").mockResolvedValue([]);
    const create = vi.spyOn(platformApi, "createDelegation");
    const user = userEvent.setup();
    render(<DelegationsCard />);
    await user.click(await screen.findByRole("button", { name: "Hand over" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose who will approve for you.");
    expect(create).not.toHaveBeenCalled();
  });

  it("ends only my own open hand-over", async () => {
    vi.spyOn(platformApi, "listMyDelegations").mockResolvedValue([
      delegation(),
      delegation({ id: "d2", delegator_id: "emp-9", delegator_name: "Kiran Das", delegate_id: ME, delegate_name: "Ravi Shah" }),
      delegation({ id: "d3", state: "ended" }),
    ]);
    const end = vi.spyOn(platformApi, "endDelegation").mockResolvedValue(delegation({ state: "ended" }));
    const user = userEvent.setup();
    render(<DelegationsCard />);
    const table = await screen.findByRole("table", { name: "Hand-overs" });
    expect(within(table).getAllByRole("button", { name: "End now" })).toHaveLength(1);
    expect(within(table).getByText("Kiran Das")).toBeInTheDocument();
    await user.click(within(table).getByRole("button", { name: "End now" }));
    await waitFor(() => expect(end).toHaveBeenCalledWith("d1"));
  });
});

describe("Company hand-overs (Approvals settings)", () => {
  it("lists every hand-over and lets an approvals admin end one", async () => {
    vi.spyOn(platformApi, "listCompanyDelegations").mockResolvedValue([delegation(), delegation({ id: "d3", state: "ended" })]);
    const end = vi.spyOn(platformApi, "endDelegation").mockResolvedValue(delegation({ state: "ended" }));
    const user = userEvent.setup();
    const { unmount } = render(<CompanyDelegationsCard canEnd />);
    const table = await screen.findByRole("table", { name: "Company hand-overs" });
    const ends = within(table).getAllByRole("button", { name: "End Ravi Shah's hand-over" });
    expect(ends).toHaveLength(1);
    await user.click(ends[0]);
    await waitFor(() => expect(end).toHaveBeenCalledWith("d1"));
    unmount();

    render(<CompanyDelegationsCard canEnd={false} />);
    await screen.findByRole("table", { name: "Company hand-overs" });
    expect(screen.queryByRole("button", { name: /hand-over/ })).toBeNull();
  });

  it("says so when nobody handed over", async () => {
    vi.spyOn(platformApi, "listCompanyDelegations").mockResolvedValue([]);
    render(<CompanyDelegationsCard canEnd />);
    expect(await screen.findByText("Nobody has handed over approvals.")).toBeInTheDocument();
  });
});
