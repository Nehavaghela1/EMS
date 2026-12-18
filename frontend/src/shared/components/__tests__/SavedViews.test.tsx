import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import type { CurrentUser } from "../../../app/auth-context";
import { SavedViews } from "../SavedViews";
import { applyViewColumns, applyViewCriteria, type AppliedView } from "../savedViewRules";
import type { SavedView } from "../../api/savedViews";

/**
 * Package UI-02 Job B: the one "Create View" component. Visibility rules (private,
 * everyone, specific, other company) are the server's and are proven by
 * tests/rules/test_55_saved_views.py; here: what the person sees and what is sent.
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

function userWith(level: "view" | "operate"): CurrentUser {
  return {
    id: "usr-1",
    email: "e@example.com",
    role: "employee",
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-1", first_name: "Esha", last_name: "E" },
    permissions: [],
    grants: { "platform.saved_views": { level, scope: "own", mode: "default" } },
  } as unknown as CurrentUser;
}

const COLUMNS = [
  { key: "employee_name", label: "Employee name" },
  { key: "email", label: "Work email" },
  { key: "department", label: "Department" },
];

/** The server, in memory: what was posted comes back on the next GET. */
let stored: SavedView[] = [];
const requests: { method: string; url: string; data: unknown; params: unknown }[] = [];

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  requests.push({ method, url, data: body, params: config.params });
  let data: unknown = [];
  let status = 200;
  if (url === "/saved-views" && method === "get") data = stored;
  else if (url === "/saved-views" && method === "post") {
    const view: SavedView = {
      ...body,
      id: `view-${stored.length + 1}`,
      shares: body.shares,
      created_by: "usr-1",
      is_mine: true,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
    stored = [...stored, view];
    data = view;
    status = 201;
  } else if (url === "/employees") {
    data = {
      items: [
        { id: "emp-2", user_id: "usr-2", first_name: "Visible", last_name: "Person" },
        { id: "emp-3", user_id: null, first_name: "No", last_name: "Login" },
      ],
      total: 2,
    };
  } else if (url === "/departments") data = { items: [{ id: "dep-a", name: "Sales" }], total: 1 };
  return Promise.resolve({ status, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function view(overrides: Partial<SavedView> = {}): SavedView {
  return {
    id: "view-9",
    entity: "employees",
    name: "Sales only",
    is_default: false,
    visibility: "private",
    columns: ["department", "employee_name"],
    criteria: [{ field: "department", operator: "equals", value: "Sales" }],
    shares: [],
    created_by: "usr-1",
    is_mine: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function mount(onChange: (v: AppliedView | null) => void = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <SavedViews entity="employees" columns={COLUMNS} onChange={onChange} />
    </QueryClientProvider>,
  );
}

const original = apiClient.defaults.adapter;

beforeEach(() => {
  stored = [];
  requests.length = 0;
  mockUser = userWith("operate");
  apiClient.defaults.adapter = adapter;
});

afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
});

describe("SavedViews", () => {
  it("creates a view; after a reload its columns (in order) and criteria come back", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    mount(onChange);

    await user.click(await screen.findByRole("button", { name: "Create view" }));
    await user.type(screen.getByLabelText("View name"), "Sales team");
    await user.click(screen.getByLabelText("Set as default"));
    // Hide the email column, then move Department to the front.
    await user.click(screen.getByRole("checkbox", { name: "Work email" }));
    await user.click(screen.getByRole("button", { name: "Move Department up" }));
    // Two condition rows are offered from the start, joined by AND.
    expect(screen.getByLabelText("Condition 2 field")).toBeInTheDocument();
    expect(screen.getByText("AND")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Condition 1 field"), "department");
    await user.selectOptions(screen.getByLabelText("Condition 1 operator"), "equals");
    await user.type(screen.getByLabelText("Condition 1 value"), "Sales");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(requests.some((r) => r.method === "post")).toBe(true));
    const posted = requests.find((r) => r.method === "post")?.data;
    expect(posted).toEqual({
      entity: "employees",
      name: "Sales team",
      is_default: true,
      visibility: "private",
      columns: ["department", "employee_name"],
      criteria: [{ field: "department", operator: "equals", value: "Sales" }],
      shares: [],
    });
    await waitFor(() =>
      expect(onChange).toHaveBeenLastCalledWith({
        id: "view-1",
        name: "Sales team",
        columns: ["department", "employee_name"],
        criteria: [{ field: "department", operator: "equals", value: "Sales" }],
      }),
    );

    // Reload: a fresh mount reads the stored view and applies it as the default.
    cleanup();
    const afterReload = vi.fn();
    mount(afterReload);
    await waitFor(() =>
      expect(afterReload).toHaveBeenCalledWith({
        id: "view-1",
        name: "Sales team",
        columns: ["department", "employee_name"],
        criteria: [{ field: "department", operator: "equals", value: "Sales" }],
      }),
    );
    expect(screen.getByLabelText("View")).toHaveValue("view-1");
  });

  it("picking a shared view applies it; the standard view clears it", async () => {
    stored = [view({ is_mine: false, visibility: "everyone" })];
    const user = userEvent.setup();
    const onChange = vi.fn();
    mount(onChange);
    await user.selectOptions(await screen.findByLabelText("View"), await screen.findByRole("option", { name: "Sales only" }));
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ id: "view-9", columns: ["department", "employee_name"] }));
    // Someone else's view: it can be used, not edited or deleted.
    expect(screen.queryByRole("button", { name: "Edit view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete view" })).toBeNull();
    await user.selectOptions(screen.getByLabelText("View"), "");
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it("the specific-share people list is the server's scoped employee list, people with a login only", async () => {
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByRole("button", { name: "Create view" }));
    await user.click(screen.getByLabelText("Specific users, departments, roles or locations"));
    const users = screen.getByLabelText("Users");
    await waitFor(() => expect(within(users).getByRole("option", { name: "Visible Person" })).toBeInTheDocument());
    expect(within(users).queryByRole("option", { name: "No Login" })).toBeNull();
    expect(requests.some((r) => r.url === "/employees")).toBe(true);
  });

  it("with a view grant there is no Create, Edit, Delete or Save in the DOM", async () => {
    mockUser = userWith("view");
    stored = [view()];
    const user = userEvent.setup();
    mount();
    await user.selectOptions(await screen.findByLabelText("View"), await screen.findByRole("option", { name: "Sales only" }));
    expect(screen.queryByRole("button", { name: "Create view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Edit view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });
});

describe("savedViewRules", () => {
  const cols = [
    { key: "select_checkbox", render: () => "" },
    { key: "name", render: (r: { name: string }) => r.name },
    { key: "dept", render: (r: { dept: string }) => r.dept },
    { key: "actions", render: () => "" },
  ];

  it("keeps pinned columns in place and shows the view's columns in its order", () => {
    const applied = applyViewColumns(cols, { id: "v", name: "v", columns: ["dept", "name"], criteria: [] });
    expect(applied.map((c) => c.key)).toEqual(["select_checkbox", "dept", "name", "actions"]);
  });

  it("filters rows on every condition (AND)", () => {
    const rows = [
      { name: "Asha", dept: "Sales" },
      { name: "Bala", dept: "Sales" },
      { name: "Chen", dept: "Ops" },
    ];
    const v: AppliedView = {
      id: "v",
      name: "v",
      columns: [],
      criteria: [
        { field: "dept", operator: "equals", value: "sales" },
        { field: "name", operator: "starts_with", value: "b" },
      ],
    };
    expect(applyViewCriteria(rows, v).map((r) => r.name)).toEqual(["Bala"]);
  });
});
