import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { ApprovalInboxPage } from "../pages/ApprovalInboxPage";
import * as platformApi from "../api";
import type { ApprovalInboxItem } from "../api";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

const ITEM: ApprovalInboxItem = {
  id: "r1",
  form: "profile_change",
  form_label: "Profile change requests",
  entity_id: "pc1",
  requester_employee_id: "e1",
  requester_name: "Asha Rao",
  requester_code: "AC-1",
  summary: "Change phone",
  level: 1,
  level_count: 2,
  created_at: "2026-12-10T00:00:00Z",
};

function renderPage() {
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  // Package 25 phase 3: the inbox page also shows the hand-over card.
  vi.spyOn(platformApi, "listMyDelegations").mockResolvedValue([]);
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", email: "hr@acme.test", role: "hr_admin", company_id: "c", grants: {} } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/approvals"]}>
        <ApprovalInboxPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Package 4.3: ApprovalInboxPage", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("lists what is waiting and approves with a comment", async () => {
    vi.spyOn(platformApi, "getApprovalInbox").mockResolvedValueOnce([ITEM]).mockResolvedValueOnce([]);
    const decide = vi.spyOn(platformApi, "decideApproval").mockResolvedValue({ id: "r1", outcome: "advanced", status: "pending" });
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText("Change phone")).toBeInTheDocument();
    expect(screen.getByText(/level 1 of 2/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Comment for Asha Rao"), "Fine");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(decide).toHaveBeenCalledWith("r1", true, "Fine");
    expect(await screen.findByRole("status")).toHaveTextContent("passed to the next approver");
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
  });

  it("rejects", async () => {
    vi.spyOn(platformApi, "getApprovalInbox").mockResolvedValue([ITEM]);
    const decide = vi.spyOn(platformApi, "decideApproval").mockResolvedValue({ id: "r1", outcome: "rejected", status: "rejected" });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Reject" }));
    expect(decide).toHaveBeenCalledWith("r1", false, null);
    expect(await screen.findByRole("status")).toHaveTextContent("Rejected.");
  });
});
