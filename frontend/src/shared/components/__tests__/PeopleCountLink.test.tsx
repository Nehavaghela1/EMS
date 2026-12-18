import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route, useParams } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import { ToastProvider } from "../../../app/toast-context";
import type { CurrentUser } from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { PeopleCountLink } from "../PeopleCountLink";
import { EmployeeListPage } from "../../../modules/hr/pages/EmployeeListPage";

/**
 * Package UI-02 Job C: a count of people opens the filtered Employees list, and a row
 * there opens that person. One person behaves exactly like fifty.
 */

let mockUser: CurrentUser | null = null;

vi.mock("../../../app/auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    status: "authenticated",
    logout: vi.fn(),
    establishSession: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

function signedIn(role: "hr_admin" | "employee"): CurrentUser {
  return {
    id: `usr-${role}`,
    email: `${role}@example.com`,
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: null,
    permissions: [],
    grants: defaultGrants(role),
  } as unknown as CurrentUser;
}

const employeeRequests: Record<string, unknown>[] = [];

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const url = config.url ?? "";
  let data: unknown = Object.assign([], { items: [], total: 0 });
  if (url === "/employees") {
    employeeRequests.push({ ...config.params });
    data = {
      items: [
        {
          id: "emp-7",
          user_id: "usr-7",
          company_id: "cmp-1",
          employee_code: "EMP007",
          first_name: "Priya",
          last_name: "Sharma",
          email: "priya@example.com",
          department_id: "dept-1",
          department_name: "Sales",
          position: "Analyst",
          is_active: true,
          invitation_status: "activated",
          employment_type: "full_time",
          created_at: "2025-01-01T00:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      limit: 20,
      pages: 1,
      has_next: false,
    };
  }
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function Profile() {
  const { id } = useParams();
  return <p>Profile of {id}</p>;
}

function mount(count: number) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <MemoryRouter initialEntries={["/settings/designations"]}>
          <Routes>
            <Route
              path="/settings/designations"
              element={<PeopleCountLink count={count} filter={{ designation_id: "des-1" }}>{`${count} users`}</PeopleCountLink>}
            />
            <Route path="/employees" element={<EmployeeListPage />} />
            <Route path="/employees/:id" element={<Profile />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const original = apiClient.defaults.adapter;

beforeEach(() => {
  employeeRequests.length = 0;
  mockUser = signedIn("hr_admin");
  apiClient.defaults.adapter = adapter;
});

afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
});

describe("PeopleCountLink", () => {
  it("a count of one is a link, not plain text (the case that regresses)", () => {
    mount(1);
    expect(screen.getByRole("link", { name: "1 users" })).toHaveAttribute("href", "/employees?designation_id=des-1");
  });

  it("clicking the count opens the list filtered to those people; clicking a row opens that person", async () => {
    const user = userEvent.setup();
    mount(1);
    await user.click(screen.getByRole("link", { name: "1 users" }));

    const row = (await screen.findAllByText(/Priya\s+Sharma/))[0];
    // The existing employee-list endpoint, filtered: no endpoint per entity.
    await waitFor(() => expect(employeeRequests.some((p) => p.designation_id === "des-1")).toBe(true));

    await user.click(row);
    expect(await screen.findByText("Profile of emp-7")).toBeInTheDocument();
  });

  it("without hr.employees at view it is plain text, not a link", () => {
    mockUser = signedIn("employee");
    mount(2);
    expect(screen.getByText("2 users")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
