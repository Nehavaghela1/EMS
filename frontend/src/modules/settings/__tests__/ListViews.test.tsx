import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import type { CompanyLocation } from "../../identity/api";
import type { GroupListItem } from "../../hr/api";
import { LocationListPage } from "../pages/LocationListPage";
import { GroupsPage } from "../pages/GroupsPage";

/**
 * Package 20: the settings list screens (work locations, groups) take the shared list
 * header, and the person's own default saved view decides which columns show. Only the
 * network is mocked (the axios adapter); the pages, the header and the tables are real.
 */

const LOCATIONS: CompanyLocation[] = [
  {
    id: "hq",
    company_id: "c1",
    name: "Head Office",
    code: "HQ",
    address_line1: "",
    city: "Pune",
    state: "MH",
    postal_code: "",
    country: "IN",
    is_primary: true,
    is_active: true,
    created_at: "",
    updated_at: "",
  },
];
const GROUPS: GroupListItem[] = [
  { id: "g1", name: "Sales team", description: "Everyone in sales", match: "all", is_system: false, member_count: 4 },
];

let views: SavedView[] = [];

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
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function respond(config: InternalAxiosRequestConfig, data: unknown): Promise<AxiosResponse> {
  return Promise.resolve({ data, status: 200, statusText: "OK", headers: {}, config });
}

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const url = config.url ?? "";
  const params = (config.params ?? {}) as { entity?: string };
  if (url === "/saved-views") return respond(config, views.filter((v) => v.entity === params.entity));
  if (url === "/companies/locations") return respond(config, LOCATIONS);
  if (url === "/groups") return respond(config, GROUPS);
  if (url === "/employees" || url === "/departments")
    return respond(config, { items: [], page: 1, limit: 100, total: 0, pages: 0, has_next: false });
  const response = { data: { detail: "Not found" }, status: 404, statusText: "Not Found", headers: {}, config };
  return Promise.reject(new AxiosError("Not found", "ERR_BAD_REQUEST", config, null, response));
}

function signIn(grants: Record<string, { level: string; scope: string; mode: string }>) {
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
      grants,
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage(page: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter>{page}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function headers(): string[] {
  return screen.getAllByRole("columnheader").map((th) => (th.textContent ?? "").trim()).filter(Boolean);
}

const original = apiClient.defaults.adapter;

describe("Package 20: settings lists use the shared list view", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    views = [];
    apiClient.defaults.adapter = adapter;
  });
  afterEach(() => {
    apiClient.defaults.adapter = original;
  });

  it("Locations: the list header shows, and my default view picks the columns", async () => {
    signIn({ "company.locations": { level: "configure", scope: "company", mode: "role" } });
    views = [view("locations", ["code", "name"])];
    renderPage(<LocationListPage />);
    await screen.findByRole("option", { name: "Mine" });
    expect(await screen.findByText("Head Office")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    // The row actions column is pinned: it stays whatever the view picks.
    expect(headers()).toEqual(["Code", "Name", "Actions"]);
  });

  it("Groups: the list header shows, and my default view picks the columns", async () => {
    signIn({ "hr.groups": { level: "configure", scope: "company", mode: "role" } });
    views = [view("groups", ["name", "member_count"])];
    renderPage(<GroupsPage />);
    await screen.findByRole("option", { name: "Mine" });
    expect(await screen.findByText("Sales team")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    expect(headers()).toEqual(["Name", "Members"]);
  });
});
