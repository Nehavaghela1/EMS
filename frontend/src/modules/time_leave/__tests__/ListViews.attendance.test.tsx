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
import type { Page } from "../../../shared/api/pagination";
import type { Attendance } from "../api";
import { AttendancePage } from "../pages/AttendancePage";

/**
 * Package 20: the attendance history takes the shared list header, and the person's own
 * default saved view decides which columns show. Only the network is mocked (the axios
 * adapter); the page, the header and the table are real.
 */

const RECORD: Attendance = {
  id: "at1",
  employee_id: "emp-1",
  employee_name: "Asha Rao",
  employee_code: "E1",
  department_name: "Sales",
  date: "2026-12-01",
  check_in: null,
  check_out: null,
  status: "present",
  hours_worked: null,
  source: "web-punch",
  notes: null,
  created_at: "2026-12-01T00:00:00Z",
};
const HISTORY: Page<Attendance> = { items: [RECORD], page: 1, limit: 20, total: 1, pages: 1, has_next: false };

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
  "/attendance": HISTORY,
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

describe("Package 20: the attendance list uses the shared list view", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    views = [];
    apiClient.defaults.adapter = adapter;
    signIn("hr_admin");
  });
  afterEach(() => {
    apiClient.defaults.adapter = original;
  });

  it("Attendance: the list header shows, and my default view picks the columns", async () => {
    views = [view("attendance", ["source", "date"])];
    renderPage(<AttendancePage />);
    await expectView("web-punch", ["Source", "Date"]);
  });
});
