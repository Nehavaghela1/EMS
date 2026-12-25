import type { ReactNode } from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import type { SavedView, SavedViewEntity } from "../../../shared/api/savedViews";
import type { Page } from "../../../shared/api/pagination";
import type { Holiday, OptionalHolidayClaim, Shift } from "../api";
import { ShiftsPage } from "../pages/ShiftsPage";
import { HolidaysPage } from "../pages/HolidaysPage";

/**
 * Package 20: the time and leave list screens take the shared list header, and the
 * person's own default saved view decides which columns show. Only the network is
 * mocked (the axios adapter); the pages, the header and the tables are real.
 */

const YEAR = new Date().getFullYear();

const SHIFTS: Page<Shift> = {
  items: [
    {
      id: "s1",
      name: "General",
      start_time: "09:00:00",
      end_time: "18:00:00",
      break_minutes: 60,
      night_allowance: null,
      is_active: true,
      created_at: "2026-01-01T00:00:00Z",
    },
  ],
  page: 1,
  limit: 20,
  total: 1,
  pages: 1,
  has_next: false,
};
const HOLIDAYS: Holiday[] = [
  { id: "h1", name: "Founders Day", date: `${YEAR}-03-01`, is_optional: true, applies_to_department_id: null },
];
const CLAIMS: OptionalHolidayClaim[] = [
  {
    id: "c1",
    holiday_id: "h1",
    employee_id: "e1",
    holiday_name: "Founders Day",
    holiday_date: `${YEAR}-03-01`,
    employee_name: "Asha Rao",
    created_at: "2026-01-01T00:00:00Z",
  },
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
  if (url === "/shifts") return respond(config, SHIFTS);
  if (url === "/holidays") return respond(config, HOLIDAYS);
  if (url === "/holidays/optional/claims") return respond(config, CLAIMS);
  if (url === "/companies/locations") return respond(config, []);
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

describe("Package 20: time and leave lists use the shared list view", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    views = [];
    apiClient.defaults.adapter = adapter;
  });
  afterEach(() => {
    apiClient.defaults.adapter = original;
  });

  it("Shifts: the list header shows, and my default view picks the columns", async () => {
    signIn({ "time_leave.shifts": { level: "configure", scope: "company", mode: "role" } });
    views = [view("shifts", ["name", "start_time"])];
    renderPage(<ShiftsPage />);
    expect(await screen.findByText("General")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    await screen.findByRole("option", { name: "Mine" });
    expect(headers()).toEqual(["Name", "Start"]);
  });

  it("Holidays: the list header shows, and my default view picks the columns", async () => {
    signIn({ "time_leave.holidays": { level: "configure", scope: "company", mode: "role" } });
    views = [view("holidays", ["name", "type"])];
    renderPage(<HolidaysPage />);
    await screen.findByRole("option", { name: "Mine" });
    expect(await screen.findByText("Founders Day")).toBeInTheDocument();
    expect(screen.getByTestId("list-header")).toBeInTheDocument();
    expect(headers()).toEqual(["Holiday", "Type"]);
  });

  it("Optional holidays taken: the list header shows, and my default view picks the columns", async () => {
    const user = userEvent.setup();
    signIn({ "time_leave.holidays": { level: "configure", scope: "company", mode: "role" } });
    views = [view("optional_holidays", ["employee_name", "holiday_date"])];
    renderPage(<HolidaysPage />);
    await screen.findByText("Founders Day");
    await user.click(screen.getByRole("tab", { name: "Optional holidays taken" }));
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    const header = screen.getByTestId("list-header");
    await within(header).findByRole("option", { name: "Mine" });
    expect(headers()).toEqual(["Employee", "Date"]);
  });
});
