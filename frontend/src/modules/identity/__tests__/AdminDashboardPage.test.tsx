import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AdminDashboardPage } from "../pages/AdminDashboardPage";
import * as identityApi from "../api";
import * as platformApi from "../../platform/api";

// The super admin's page read the company dashboard (/dashboard), which refuses super
// admin: every visit showed "You do not have access to this". It reads only the
// platform's own statistics now.

describe("AdminDashboardPage (super admin)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(platformApi, "fetchPlatformOverviewStats").mockResolvedValue({
      companies_by_status: { active: 42, pending: 7, deactivated: 0, rejected: 1 },
      companies_created_this_month: 3,
      total_users: 81,
      total_employees: 166,
      total_net_paid_this_month: "0.00",
      total_net_paid_last_month: "0.00",
    } as Awaited<ReturnType<typeof platformApi.fetchPlatformOverviewStats>>);
    vi.spyOn(platformApi, "listPlatformCompanyStats").mockResolvedValue({
      items: [], total: 0, page: 1, limit: 20, pages: 0,
    } as unknown as Awaited<ReturnType<typeof platformApi.listPlatformCompanyStats>>);
    vi.spyOn(identityApi, "listPendingCompanies").mockResolvedValue({
      items: [], total: 0, page: 1, limit: 20, pages: 0,
    } as unknown as Awaited<ReturnType<typeof identityApi.listPendingCompanies>>);
    vi.spyOn(identityApi, "listCompanies").mockResolvedValue({
      items: [], total: 0, page: 1, limit: 20, pages: 0,
    } as unknown as Awaited<ReturnType<typeof identityApi.listCompanies>>);
  });

  it("never asks the company dashboard, and shows the platform's own counts", async () => {
    const dashboard = vi.spyOn(platformApi, "fetchDashboard");
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AdminDashboardPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("166")).toBeInTheDocument();
    expect(screen.getByText("81")).toBeInTheDocument();
    expect(screen.getByText(/Pending Approvals \(7\)/)).toBeInTheDocument();
    expect(dashboard).not.toHaveBeenCalled();
  });
});
