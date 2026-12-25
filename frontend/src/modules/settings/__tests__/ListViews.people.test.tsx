import type { ReactNode } from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import type { PeopleListItem } from "../../hr/api";
import type { SupportTicket } from "../../platform/supportApi";
import { PeopleListPage } from "../pages/PeopleListPage";
import { SupportPage } from "../support/SupportPage";

/**
 * Package 20: the settings lists in this file (designations, grades, employment types,
 * support tickets) take the shared list header, and the person's own default saved view
 * decides which columns show (the row actions column is pinned and always stays). Only
 * the network is mocked (the axios adapter).
 */

function item(id: string, name: string, over: Partial<PeopleListItem> = {}): PeopleListItem {
  return { id, name, code: null, is_active: true, display_order: 0, department_id: null, category: null, in_use: 0, ...over };
}

const TICKET: SupportTicket = {
  id: "t1",
  number: 1,
  reference: "T-00001",
  subject: "Payslip will not open",
  category: "problem",
  category_label: "Something is not working",
  status: "in_progress",
  raised_by: "Asha Rao",
  created_at: "2026-12-20T10:00:00Z",
  updated_at: "2026-12-21T10:00:00Z",
};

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

const ROUTES: Record<string, unknown> = {
  "/people-lists/designations": [item("d1", "Engineer", { in_use: 2 })],
  "/people-lists/grades": [item("g1", "Junior", { code: "L1" })],
  "/people-lists/employment-types": [item("t1", "Permanent", { category: "full_time" })],
  "/support/tickets": [TICKET],
  "/support/categories": [{ key: "problem", label: "Something is not working" }],
};

function respond(config: InternalAxiosRequestConfig, data: unknown): Promise<AxiosResponse> {
  return Promise.resolve({ data, status: 200, statusText: "OK", headers: {}, config });
}

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const url = config.url ?? "";
  const params = (config.params ?? {}) as { entity?: string };
  if (url === "/saved-views") return respond(config, views.filter((v) => v.entity === params.entity));
  if (url in ROUTES && (config.method ?? "get") === "get") return respond(config, ROUTES[url]);
  const response = { data: { detail: "Not found" }, status: 404, statusText: "Not Found", headers: {}, config };
  return Promise.reject(new AxiosError("Not found", "ERR_BAD_REQUEST", config, null, response));
}

function signIn(role: AuthContextModule.UserRole = "hr_admin") {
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
      grants: defaultGrants(role),
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter>{node}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

function headers(): string[] {
  return screen
    .getAllByRole("columnheader")
    .map((th) => (th.textContent ?? "").trim())
    .filter(Boolean);
}

/** The header is there, my default view is chosen, and only its columns show. */
async function expectView(rowText: string, expected: string[]) {
  const header = await screen.findByTestId("list-header");
  await within(header).findByRole("option", { name: "Mine" });
  await waitFor(() => expect(headers()).toEqual(expected));
  expect(screen.getByText(rowText)).toBeInTheDocument();
}

const original = apiClient.defaults.adapter;

describe("Package 20: settings lists use the shared list view", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    views = [];
    apiClient.defaults.adapter = adapter;
    signIn("owner");
  });
  afterEach(() => {
    apiClient.defaults.adapter = original;
  });

  it("Designations: the list header shows, and my default view picks the columns", async () => {
    views = [view("designations", ["name", "usage"])];
    renderPage(<PeopleListPage kind="designations" />);
    await expectView("2 users", ["Name", "Usage", "Actions"]);
  });

  it("Grades keep their own views: the list header shows, and my default view picks the columns", async () => {
    views = [view("designations", ["usage"]), view("grades", ["code", "name"])];
    renderPage(<PeopleListPage kind="grades" />);
    await expectView("L1", ["Code", "Name", "Actions"]);
  });

  it("Employment types keep their own views: the list header shows, and my default view picks the columns", async () => {
    views = [view("employment_types", ["category", "name"])];
    renderPage(<PeopleListPage kind="employment-types" />);
    await expectView("Permanent", ["Payroll treatment", "Name", "Actions"]);
  });

  it("Support tickets: the list header shows, and my default view picks the columns", async () => {
    views = [view("support_tickets", ["reference", "subject"])];
    renderPage(<SupportPage />);
    await expectView("T-00001", ["Ticket", "Subject"]);
  });
});
