import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { GroupsPage } from "../pages/GroupsPage";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import type { Department, Employee, Group } from "../../hr/api";
import type { CompanyLocation } from "../../identity/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

/** Package 20: the list header loads saved views through react-query. */
function testQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

function signIn(role: AuthContextModule.UserRole) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      grants: defaultGrants(role),
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  } as unknown as ReturnType<typeof AuthContextModule.useAuth>);
}

const SALES = { id: "d-sales", name: "Sales" } as Department;
const ASHA = { id: "e-asha", first_name: "Asha", last_name: "Rao", employee_code: "AC-0001" } as Employee;

const GROUP: Group = {
  id: "g1",
  name: "Sales team",
  description: "Everyone in sales",
  match: "all",
  is_system: false,
  member_count: 1,
  conditions: [{ field: "department", operator: "in", values: ["d-sales"] }],
  members: [],
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

function page<T>(items: T[]) {
  return { items, page: 1, limit: 20, total: items.length, pages: 1, has_next: false };
}

function stubLookups() {
  vi.spyOn(hrApi, "listDepartments").mockResolvedValue(page([SALES]));
  vi.spyOn(identityApi, "listLocations").mockResolvedValue([] as CompanyLocation[]);
  vi.spyOn(hrApi, "listEmployees").mockResolvedValue(page([ASHA]));
}

function renderPage() {
  return render(
    <QueryClientProvider client={testQueryClient()}><MemoryRouter initialEntries={["/settings/groups"]}>
      <GroupsPage />
    </MemoryRouter></QueryClientProvider>,
  );
}

describe("Package 3.2: GroupsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    stubLookups();
  });

  it("lists groups with their member counts", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([
      { ...GROUP },
      { id: "g2", name: "Department: Eng", description: null, match: "all", is_system: true, member_count: 4 },
    ]);
    renderPage();

    const row = await screen.findByRole("row", { name: /sales team/i });
    expect(within(row).getByText("1")).toBeInTheDocument();
    expect(screen.getByText("Kept by EMS Pro")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New group" })).toBeInTheDocument();
  });

  it("says what to do when there are no groups", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/no groups yet/i)).toBeInTheDocument();
  });

  it("creates a group from a condition and a named person", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([]);
    const create = vi.spyOn(hrApi, "createGroup").mockResolvedValue({ ...GROUP });
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "New group" }));
    await user.type(screen.getByLabelText("Name"), "Sales team");
    await user.click(screen.getByRole("button", { name: "Add condition" }));
    await user.selectOptions(screen.getByLabelText("Condition 1 values"), "d-sales");
    await user.selectOptions(screen.getByLabelText("Add a person"), "e-asha");
    await user.selectOptions(screen.getByLabelText("Asha Rao (AC-0001) mode"), "exclude");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(create).toHaveBeenCalledWith({
      name: "Sales team",
      description: null,
      match: "all",
      conditions: [{ field: "department", operator: "in", values: ["d-sales"] }],
      members: [{ employee_id: "e-asha", mode: "exclude" }],
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Group saved.");
  });

  it("previews who an unsaved definition matches", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([]);
    const preview = vi.spyOn(hrApi, "previewGroup").mockResolvedValue(
      page([{ id: "e-asha", employee_code: "AC-0001", name: "Asha Rao", department_id: "d-sales", position: null }]),
    );
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "New group" }));
    await user.click(screen.getByRole("button", { name: "Add condition" }));
    await user.selectOptions(screen.getByLabelText("Condition 1 values"), "d-sales");
    await user.click(screen.getByRole("button", { name: "Update preview" }));

    expect(preview).toHaveBeenCalledWith({
      match: "all",
      conditions: [{ field: "department", operator: "in", values: ["d-sales"] }],
      members: [],
    });
    expect(await screen.findByText("1 person")).toBeInTheDocument();
    expect(screen.getByText("Asha Rao")).toBeInTheDocument();
  });

  it("opens a group read-only for a manager", async () => {
    signIn("manager");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([{ ...GROUP }]);
    vi.spyOn(hrApi, "getGroup").mockResolvedValue({ ...GROUP });
    vi.spyOn(hrApi, "listGroupMembers").mockResolvedValue(page([]));
    const user = userEvent.setup();
    renderPage();

    expect(screen.queryByRole("button", { name: "New group" })).toBeNull();
    await user.click(await screen.findByRole("button", { name: "Sales team" }));
    expect(await screen.findByLabelText("Name")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add condition" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete group" })).toBeNull();
  });

  it("keeps a product-kept group read-only even for HR", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([{ ...GROUP, is_system: true }]);
    vi.spyOn(hrApi, "getGroup").mockResolvedValue({ ...GROUP, is_system: true });
    vi.spyOn(hrApi, "listGroupMembers").mockResolvedValue(page([]));
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Sales team" }));
    expect(await screen.findByText(/kept by EMS Pro and cannot be changed/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("shows the server's refusal when a save is rejected", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "listGroups").mockResolvedValue([]);
    const conflict = new AxiosError("Conflict", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 409,
      statusText: "Conflict",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: { error: { code: "conflict", message: "A group with this name already exists.", details: null, request_id: "r" } },
    });
    vi.spyOn(hrApi, "createGroup").mockRejectedValue(conflict);
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "New group" }));
    await user.type(screen.getByLabelText("Name"), "Sales team");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A group with this name already exists.");
  });
});
