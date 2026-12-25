import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup, within, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../../../app/api-client";
import type { CurrentUser } from "../../../app/auth-context";
import type { NavScope } from "../../../app/moduleNav";
import { DataTable, type DataTableColumn } from "../../ui";
import { ListHeader } from "../ListHeader";
import { BulkActionsBar } from "../BulkActionsBar";
import { useListView } from "../useListView";
import type { SavedView } from "../../api/savedViews";

/**
 * Package 20: the shared list header, the hook behind it, and the bulk actions bar, on a
 * real table. Who may read a view, the company default rules, the export's columns and
 * masking are the server's and are proven by tests/rules/test_20_list_views.py; here:
 * what the person sees and what is sent.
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

type Grant = { level: string; scope: string; mode: string };

function userWith(grants: Record<string, Grant>, role = "employee"): CurrentUser {
  return {
    id: "usr-1",
    email: "e@example.com",
    role,
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-1", first_name: "Esha", last_name: "E" },
    permissions: [],
    grants,
  } as unknown as CurrentUser;
}

const OPERATE = {
  "platform.saved_views": { level: "operate", scope: "own", mode: "default" },
  "platform.list_export": { level: "operate", scope: "own", mode: "default" },
};

interface Row {
  id: string;
  name: string;
  dept: string;
  city: string;
  code: string;
  grade: string;
  phone: string;
  email: string;
  manager: string;
  joined: string;
  status: string;
}

const KEYS = ["name", "dept", "city", "code", "grade", "phone", "email", "manager", "joined", "status"] as const;
const LABELS: Record<(typeof KEYS)[number], string> = {
  name: "Name",
  dept: "Department",
  city: "City",
  code: "Code",
  grade: "Grade",
  phone: "Phone",
  email: "Email",
  manager: "Manager",
  joined: "Joined",
  status: "Status",
};
const COLUMNS: DataTableColumn<Row>[] = KEYS.map((k) => ({ key: k, header: LABELS[k], render: (r: Row) => r[k] }));

function row(i: number, dept: string): Row {
  return {
    id: `r${i}`,
    name: `Person ${i}`,
    dept,
    city: "Pune",
    code: `E${i}`,
    grade: "G1",
    phone: "",
    email: `p${i}@x.test`,
    manager: "Mona",
    joined: "2024-01-01",
    status: "active",
  };
}

const ROWS: Row[] = [row(1, "Sales"), row(2, "Ops"), row(3, "Sales"), row(4, "Ops"), row(5, "Sales"), row(6, "Ops")];

let stored: SavedView[] = [];
const requests: { method: string; url: string; data: unknown }[] = [];

function adapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? "get").toLowerCase();
  const url = config.url ?? "";
  const body = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
  requests.push({ method, url, data: body });
  let data: unknown = [];
  let status = 200;
  if (url === "/saved-views" && method === "get") data = stored;
  else if (url === "/saved-views" && method === "post") {
    const created: SavedView = {
      ...body,
      id: `view-${stored.length + 1}`,
      is_company_default: false,
      created_by: "usr-1",
      is_mine: true,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    };
    stored = [...stored, created];
    data = created;
    status = 201;
  } else if (url.startsWith("/saved-views/") && method === "patch") {
    const id = url.split("/")[2];
    stored = stored.map((v) => (v.id === id ? { ...v, ...body } : v));
    data = stored.find((v) => v.id === id);
  } else if (url === "/saved-views/export") data = new Blob(["x"]);
  return Promise.resolve({ status, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

function view(overrides: Partial<SavedView> = {}): SavedView {
  return {
    id: "view-9",
    entity: "employees",
    name: "Sales only",
    is_default: false,
    is_company_default: false,
    visibility: "private",
    columns: ["code", "name", "dept"],
    criteria: [{ field: "dept", operator: "equals", value: "Sales" }],
    layout: { widths: {}, frozen: 0, density: "comfortable" },
    shares: [],
    created_by: "usr-1",
    is_mine: true,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function Screen({ onRun, withScope = false }: { onRun?: (rows: Row[]) => void; withScope?: boolean }) {
  const [scope, setScope] = useState<NavScope>("my");
  const list = useListView({ entity: "employees", columns: COLUMNS, rows: ROWS, rowKey: (r: Row) => r.id });
  return (
    <>
      <ListHeader
        list={list}
        scope={
          withScope
            ? { value: scope, onChange: setScope, permission: { key: "hr.employees", level: "view" } }
            : undefined
        }
      />
      <BulkActionsBar
        list={list}
        noun={{ one: "employee", many: "employees" }}
        actions={[
          {
            id: "deactivate",
            label: "Deactivate",
            danger: true,
            confirm: (n) => `Deactivate ${n} employees?`,
            run: (rows) => onRun?.(rows),
          },
          {
            id: "pay",
            label: "Run payroll",
            permission: { key: "payroll.runs", level: "operate" },
            run: () => undefined,
          },
        ]}
      />
      <DataTable<Row>
        columns={list.columns}
        rows={list.rows}
        rowKey={(r) => r.id}
        layout={list.layout}
        onResize={list.setWidth}
        selection={list.selection}
        selectLabel={(r) => `Select ${r.name}`}
      />
      <span data-testid="scope">{scope}</span>
    </>
  );
}

function mount(props: { onRun?: (rows: Row[]) => void; withScope?: boolean } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <Screen {...props} />
    </QueryClientProvider>,
  );
}

function headers(): string[] {
  return screen.getAllByRole("columnheader").map((h) => h.textContent ?? "").filter((t) => t !== "");
}

const original = apiClient.defaults.adapter;

beforeEach(() => {
  stored = [];
  requests.length = 0;
  mockUser = userWith(OPERATE);
  apiClient.defaults.adapter = adapter;
  window.URL.createObjectURL = vi.fn(() => "blob:x");
  window.URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = original;
});

describe("ListHeader: the view selector and its Edit link (O26)", () => {
  it("saves what is on screen as a new view, with its layout; after a reload it is the default", async () => {
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.getByRole("dialog", { name: "Save as a new view" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("View name"), "Sales team");
    await user.click(screen.getByLabelText("Set as my default"));
    await user.click(screen.getByRole("checkbox", { name: "City" }));
    await user.click(screen.getByRole("button", { name: "Move Department up" }));
    await user.selectOptions(screen.getByLabelText("Condition 1 field"), "dept");
    await user.type(screen.getByLabelText("Condition 1 value"), "Sales");
    await user.selectOptions(screen.getByLabelText("Frozen columns"), "1");
    await user.selectOptions(screen.getByLabelText("Row density"), "compact");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(requests.some((r) => r.method === "post")).toBe(true));
    const posted = requests.find((r) => r.method === "post")?.data as Record<string, unknown>;
    expect(posted.columns).toEqual(["dept", "name", "code", "grade", "phone", "email", "manager", "joined", "status"]);
    expect(posted.criteria).toEqual([{ field: "dept", operator: "equals", value: "Sales" }]);
    expect(posted.layout).toEqual({ widths: {}, frozen: 1, density: "compact" });
    expect(posted.is_default).toBe(true);
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));

    cleanup();
    mount();
    await waitFor(() => expect(screen.getByLabelText("View")).toHaveValue("view-1"));
    expect(headers()[0]).toBe("Department");
    expect(screen.getAllByRole("row")).toHaveLength(4);
  });

  it("a person's own default wins over the company default; without one the company default shows", async () => {
    stored = [
      view({ id: "co", name: "Company", is_mine: false, is_company_default: true, visibility: "everyone", columns: ["name"] }),
      view({ id: "mine", name: "Mine", is_default: true, columns: ["code"] }),
    ];
    mount();
    await waitFor(() => expect(screen.getByLabelText("View")).toHaveValue("mine"));
    expect(headers()).toEqual(["Code"]);
    expect(screen.getByRole("option", { name: "Company (company default)" })).toBeInTheDocument();

    cleanup();
    stored = [stored[0], { ...stored[1], is_default: false }];
    mount();
    await waitFor(() => expect(screen.getByLabelText("View")).toHaveValue("co"));
    expect(headers()).toEqual(["Name"]);
  });

  it("with a view grant there is no Edit, Save or Export in the DOM", async () => {
    mockUser = userWith({ "platform.saved_views": { level: "view", scope: "own", mode: "default" } });
    stored = [view()];
    mount();
    await screen.findByRole("option", { name: "Sales only" });
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("only HR sees the company default choice", async () => {
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    expect(screen.queryByLabelText(/Company default/)).toBeNull();
    cleanup();
    mockUser = userWith({ ...OPERATE, "platform.company_views": { level: "configure", scope: "company", mode: "default" } }, "hr_admin");
    mount();
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.click(screen.getByLabelText(/Company default/));
    expect(screen.getByLabelText("All employees")).toBeChecked();
    expect(screen.getByLabelText("Only me")).toBeDisabled();
  });
});

describe("unsaved changes (O27)", () => {
  it("applying without saving marks the view; Reset puts it back", async () => {
    stored = [view({ is_default: true })];
    const user = userEvent.setup();
    mount();
    await waitFor(() => expect(headers()).toEqual(["Code", "Name", "Department"]));
    expect(screen.queryByText("● Unsaved changes")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByRole("dialog", { name: "Edit view" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Move Name up" }));
    await user.click(screen.getByRole("button", { name: "Apply without saving" }));
    expect(headers()).toEqual(["Name", "Code", "Department"]);
    expect(screen.getByText("● Unsaved changes")).toBeInTheDocument();
    expect(requests.some((r) => r.method === "patch" || r.method === "post")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Reset" }));
    expect(headers()).toEqual(["Code", "Name", "Department"]);
    expect(screen.queryByText("● Unsaved changes")).toBeNull();
  });

  it("widening a column is an unsaved change; saving stores the width with the view", async () => {
    stored = [view({ is_default: true })];
    const user = userEvent.setup();
    mount();
    await waitFor(() => expect(headers()).toEqual(["Code", "Name", "Department"]));
    fireEvent.keyDown(screen.getByRole("button", { name: "Resize Name" }), { key: "ArrowRight" });
    expect(screen.getByText("● Unsaved changes")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save view" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(requests.some((r) => r.method === "patch")).toBe(true));
    const patched = requests.find((r) => r.method === "patch")?.data as { layout: { widths: Record<string, number> } };
    // jsdom measures 0px, so one step right lands on the narrowest allowed width.
    expect(patched.layout.widths).toEqual({ name: 48 });
  });

  it("a frozen column sticks to the left", async () => {
    stored = [view({ is_default: true, layout: { widths: { code: 120 }, frozen: 2, density: "compact" } })];
    mount();
    await waitFor(() => expect(headers()).toEqual(["Code", "Name", "Department"]));
    const [, code, name, dept] = screen.getAllByRole("columnheader");
    expect(code).toHaveClass("grid-frozen");
    expect(code).toHaveStyle({ left: "40px", width: "120px" });
    expect(name).toHaveClass("grid-frozen", "grid-frozen-last");
    expect(name).toHaveStyle({ left: "160px" });
    expect(dept).not.toHaveClass("grid-frozen");
  });
});

describe("row scope (O28)", () => {
  it("offers only the scopes the grant reaches", async () => {
    mockUser = userWith({ ...OPERATE, "hr.employees": { level: "view", scope: "team", mode: "default" } });
    const user = userEvent.setup();
    mount({ withScope: true });
    const group = await screen.findByRole("radiogroup", { name: "Rows" });
    expect(within(group).getAllByRole("radio").map((r) => r.textContent)).toEqual(["My data", "My team"]);
    await user.click(within(group).getByRole("radio", { name: "My team" }));
    expect(screen.getByTestId("scope")).toHaveTextContent("team");
  });

  it("is not drawn when the grant reaches only the person's own rows", async () => {
    mockUser = userWith({ ...OPERATE, "hr.employees": { level: "view", scope: "own", mode: "default" } });
    mount({ withScope: true });
    await screen.findByRole("button", { name: "Edit" });
    expect(screen.queryByRole("radiogroup", { name: "Rows" })).toBeNull();
  });
});

describe("export the current view (O31)", () => {
  it("three of ten columns and a filter: the request carries those three columns and the filtered rows", async () => {
    stored = [view({ is_default: true })];
    const user = userEvent.setup();
    mount();
    await waitFor(() => expect(headers()).toEqual(["Code", "Name", "Department"]));
    await user.click(screen.getByRole("button", { name: "Export" }));
    await waitFor(() => expect(requests.some((r) => r.url === "/saved-views/export")).toBe(true));
    const sent = requests.find((r) => r.url === "/saved-views/export")?.data as {
      view_id: string;
      columns: { key: string; label: string }[];
      rows: string[][];
    };
    expect(sent.view_id).toBe("view-9");
    expect(sent.columns).toEqual([
      { key: "code", label: "Code" },
      { key: "name", label: "Name" },
      { key: "dept", label: "Department" },
    ]);
    expect(sent.rows).toEqual([
      ["E1", "Person 1", "Sales"],
      ["E3", "Person 3", "Sales"],
      ["E5", "Person 5", "Sales"],
    ]);
    expect(await screen.findByText("Exported 3 rows.")).toBeInTheDocument();
  });
});

describe("bulk actions bar (O32)", () => {
  it("select-all takes the filtered rows only, and the confirmation says that count", async () => {
    stored = [view({ is_default: true })];
    const onRun = vi.fn();
    const user = userEvent.setup();
    mount({ onRun });
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
    expect(screen.queryByRole("region", { name: "Bulk actions" })).toBeNull();

    await user.click(screen.getByRole("checkbox", { name: "Select Person 1" }));
    const bar = screen.getByRole("region", { name: "Bulk actions" });
    expect(within(bar).getByText("1 employee selected")).toBeInTheDocument();
    await user.click(within(bar).getByRole("button", { name: "Select all 3 employees" }));
    expect(within(bar).getByText("3 employees selected")).toBeInTheDocument();
    // An action the person has no grant for is not drawn.
    expect(within(bar).queryByRole("button", { name: "Run payroll" })).toBeNull();

    await user.click(within(bar).getByRole("button", { name: "Deactivate" }));
    expect(screen.getByText("Deactivate 3 employees?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Deactivate (3)" }));
    await waitFor(() => expect(onRun).toHaveBeenCalledTimes(1));
    expect(onRun.mock.calls[0][0].map((r: Row) => r.id)).toEqual(["r1", "r3", "r5"]);
    expect(screen.queryByRole("region", { name: "Bulk actions" })).toBeNull();
  });

  it("select all under a filter never selects the hidden rows, even after the filter is removed", async () => {
    stored = [view({ id: "all", name: "All", columns: ["name", "dept"], criteria: [] }), view({ is_default: true })];
    const user = userEvent.setup();
    mount();
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(4));
    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    expect(screen.getByText("3 employees selected")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("View"), "all");
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(7));
    expect(screen.getByText("3 employees selected")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Select Person 2" })).not.toBeChecked();
  });

  it("a row selected before the filter changed and now hidden is never acted on", async () => {
    stored = [view({ id: "all", name: "All", columns: ["name", "dept"], criteria: [] }), view()];
    const onRun = vi.fn();
    const user = userEvent.setup();
    mount({ onRun });
    await screen.findByRole("option", { name: "All" });
    await user.selectOptions(screen.getByLabelText("View"), "all");
    await waitFor(() => expect(screen.getAllByRole("row")).toHaveLength(7));
    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    expect(screen.getByText("6 employees selected")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("View"), "view-9");
    expect(screen.getByText("3 employees selected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Deactivate" }));
    expect(screen.getByText("Deactivate 3 employees?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Deactivate (3)" }));
    await waitFor(() => expect(onRun).toHaveBeenCalledTimes(1));
    expect(onRun.mock.calls[0][0].map((r: Row) => r.id)).toEqual(["r1", "r3", "r5"]);
  });
});
