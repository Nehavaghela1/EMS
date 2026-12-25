import { render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AuditLogPage } from "../pages/AuditLogPage";
import { ApprovalInboxPage } from "../pages/ApprovalInboxPage";
import * as platform from "../api";
import * as savedViews from "../../../shared/api/savedViews";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 20: the audit log and the approvals inbox take saved views through the
 * shared list header. Only the network layer is mocked. */

function signIn() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u1", email: "hr@acme.test", role: "hr_admin", company_id: "c", grants: {} } as unknown as AuthContextModule.CurrentUser,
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
    created_by: "u1",
    is_mine: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
  };
}

function withViews(views: SavedView[]) {
  vi.spyOn(savedViews, "listSavedViews").mockImplementation(async (entity) => views.filter((v) => v.entity === entity));
}

function renderWith(node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function headers(): string[] {
  return screen.getAllByRole("columnheader").map((h) => h.textContent ?? "");
}

beforeEach(() => {
  vi.restoreAllMocks();
  signIn();
});

describe("audit log", () => {
  it("draws the list header and only the view's two columns; the compliance export stays", async () => {
    vi.spyOn(platform, "fetchAuditLogs").mockResolvedValue({
      items: [
        {
          id: "a1",
          company_id: "c",
          actor_user_id: "u",
          actor_email: "hr@acme.test",
          action: "EMPLOYEE_CREATED",
          entity_type: "employee",
          entity_id: "e",
          details: null,
          ip_address: null,
          user_agent: null,
          request_id: null,
          created_at: "2026-12-01T09:00:00Z",
        },
      ],
      page: 1,
      limit: 25,
      total: 1,
      pages: 1,
      has_next: false,
    });
    withViews([view("audit_log", ["action", "actor_email"])]);
    renderWith(<AuditLogPage pollMs={1} />);
    expect(await screen.findByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Action", "Who"]));
    expect(screen.getByText("EMPLOYEE_CREATED")).toBeInTheDocument();
    expect(screen.queryByText("employee")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export to CSV" })).toBeInTheDocument();
  });
});

describe("approvals inbox", () => {
  it("draws the list header and only the view's two columns, keeping the decision buttons", async () => {
    vi.spyOn(platform, "getApprovalInbox").mockResolvedValue([
      {
        id: "r1",
        form: "profile_change",
        form_label: "Change of phone",
        entity_id: "pc1",
        requester_employee_id: "e1",
        summary: "Change phone",
        requester_name: "Asha Rao",
        requester_code: "EMP-001",
        level: 1,
        level_count: 2,
        created_at: "2026-12-10T00:00:00Z",
      },
    ]);
    withViews([view("approvals", ["summary", "requester"])]);
    renderWith(<ApprovalInboxPage />);
    expect(await screen.findByTestId("list-header")).toBeInTheDocument();
    await waitFor(() => expect(headers()).toEqual(["Request", "From", ""]));
    expect(screen.queryByLabelText("Comment for Asha Rao")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  });
});
