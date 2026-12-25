import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AuditLogPage } from "../pages/AuditLogPage";
import * as platform from "../api";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 1.10 (closes the 3.5 audit-log screen gaps). */

const PAGE: platform.AuditLogListResponse = {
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
  total: 30,
  pages: 2,
  has_next: true,
};

function renderPage() {
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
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
      <MemoryRouter>
        <AuditLogPage pollMs={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("1.10 Audit log", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("lists who did what and when, and pages", async () => {
    const user = userEvent.setup();
    const fetch = vi.spyOn(platform, "fetchAuditLogs").mockResolvedValue(PAGE);
    renderPage();
    expect(await screen.findByText("EMPLOYEE_CREATED")).toBeInTheDocument();
    expect(screen.getByText("hr@acme.test")).toBeInTheDocument();
    expect(screen.getByText("30 total · page 1 of 2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(fetch).toHaveBeenLastCalledWith({ page: 2, limit: 25 }));
  });

  it("filters by action, person and dates with the server's parameter names", async () => {
    const user = userEvent.setup();
    const fetch = vi.spyOn(platform, "fetchAuditLogs").mockResolvedValue(PAGE);
    renderPage();
    await screen.findByText("EMPLOYEE_CREATED");
    await user.type(screen.getByLabelText("Action"), " LOGIN_SUCCEEDED ");
    await user.type(screen.getByLabelText("Person (email)"), "hr@acme.test");
    await user.type(screen.getByLabelText("From"), "2026-12-01");
    await user.type(screen.getByLabelText("To"), "2026-12-31");
    await user.click(screen.getByRole("button", { name: "Filter" }));
    await waitFor(() =>
      expect(fetch).toHaveBeenLastCalledWith({
        action: "LOGIN_SUCCEEDED",
        actor_email: "hr@acme.test",
        date_from: "2026-12-01",
        date_to: "2026-12-31",
        page: 1,
        limit: 25,
      }),
    );
  });

  it("exports with the filters, follows the job, then downloads", async () => {
    const user = userEvent.setup();
    vi.spyOn(platform, "fetchAuditLogs").mockResolvedValue(PAGE);
    const request = vi.spyOn(platform, "requestAuditLogExport").mockResolvedValue({ job_id: "job-1" });
    vi.spyOn(platform, "getJobStatus")
      .mockResolvedValueOnce({ job_id: "job-1", status: "started" })
      .mockResolvedValueOnce({ job_id: "job-1", status: "success", result: { row_count: 30 } });
    const download = vi.spyOn(platform, "downloadAuditLogExport").mockResolvedValue(undefined);
    renderPage();
    await screen.findByText("EMPLOYEE_CREATED");
    await user.type(screen.getByLabelText("Record type"), "employee");
    await user.click(screen.getByRole("button", { name: "Filter" }));
    await user.click(screen.getByRole("button", { name: "Export to CSV" }));
    expect(request).toHaveBeenCalledWith({ entity_type: "employee" });
    expect(await screen.findByText("Export ready (30 rows). It expires in 24 hours.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Download" }));
    expect(download).toHaveBeenCalledWith("job-1");
  });

  it("shows a failed export's message", async () => {
    const user = userEvent.setup();
    vi.spyOn(platform, "fetchAuditLogs").mockResolvedValue(PAGE);
    vi.spyOn(platform, "requestAuditLogExport").mockResolvedValue({ job_id: "job-2" });
    vi.spyOn(platform, "getJobStatus").mockResolvedValue({ job_id: "job-2", status: "failure", error: "Too many rows." });
    renderPage();
    await screen.findByText("EMPLOYEE_CREATED");
    await user.click(screen.getByRole("button", { name: "Export to CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Too many rows.");
  });
});
