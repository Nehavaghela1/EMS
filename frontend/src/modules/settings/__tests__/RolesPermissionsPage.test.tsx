import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { RolesPermissionsPage } from "../pages/RolesPermissionsPage";
import * as apiModule from "../../identity/api";
import type { CompanyRole, PermissionCell, PermissionMatrix } from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";

type Grants = NonNullable<AuthContextModule.CurrentUser["grants"]>;

/** The signed-in person: the owner (every grant) unless a role and grants are given. */
function signIn(role: "owner" | "hr_admin" = "owner", grants: Grants = {}) {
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
      grants,
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function cell(
  role: CompanyRole,
  level: PermissionCell["level"],
  scope: PermissionCell["scope"],
  editable: boolean,
): PermissionCell {
  return { role, level, scope, default_level: level, default_scope: scope, is_custom: false, editable };
}

function matrix(canEdit: boolean): PermissionMatrix {
  const editable = (role: CompanyRole) => canEdit && role !== "owner";
  return {
    roles: ["owner", "hr_admin", "manager", "employee"],
    scopes: ["own", "team", "company"],
    can_edit: canEdit,
    rows: [
      {
        key: "company.locations",
        area: "company",
        description: "Locations and branches",
        cells: [
          cell("owner", "configure", "company", editable("owner")),
          cell("hr_admin", "configure", "company", editable("hr_admin")),
          cell("manager", "view", "company", editable("manager")),
          cell("employee", "view", "company", editable("employee")),
        ],
      },
      {
        key: "payroll.runs",
        area: "payroll",
        description: "Pay runs",
        cells: [
          cell("owner", "operate", "company", editable("owner")),
          cell("hr_admin", "operate", "company", editable("hr_admin")),
          { ...cell("manager", "view", "team", editable("manager")), default_level: "none", is_custom: true },
          cell("employee", "none", "company", editable("employee")),
        ],
      },
    ],
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/permissions"]}>
      <RolesPermissionsPage />
    </MemoryRouter>,
  );
}

describe("Package 1.9 / 10.1: RolesPermissionsPage, one role at a time", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn();
  });

  async function openRole(user: ReturnType<typeof userEvent.setup>, role: string) {
    await user.click(await screen.findByRole("tab", { name: role }));
  }

  it("shows one role at a time, in tabs, with no Owner tab", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    renderPage();
    const tabs = await screen.findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["HR Admin", "Manager", "Employee"]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    const company = screen.getByRole("region", { name: "Company" });
    expect(within(company).getByRole("rowheader", { name: /Locations and branches/ })).toBeInTheDocument();
    expect(within(company).getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Feature",
      "May",
      "Whose records",
    ]);
    expect(screen.getByRole("combobox", { name: "Locations — HR Admin level" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /Manager level/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("uses plain words for what a role may do and whose records", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Employee");
    const level = screen.getByRole("combobox", { name: "Locations — Employee level" });
    expect(within(level).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "No access",
      "View only",
      "Add & edit",
      "Set up",
    ]);
    const scope = screen.getByRole("combobox", { name: "Locations — Employee scope" });
    expect(within(scope).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Own records",
      "Their team",
      "Everyone",
    ]);
  });

  it("shows the default under a feature the company has changed", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Manager");
    await user.click(within(screen.getByRole("navigation", { name: "Permission modules" })).getByRole("button", { name: "Payroll" }));
    const row = screen.getByRole("row", { name: /pay runs/i });
    expect(within(row).getByText("Default: No access")).toBeInTheDocument();
    expect(screen.getAllByText(/^Default:/)).toHaveLength(1);
  });

  it("sends only the changed choice on Save, and counts changes on the role's tab", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const saved = matrix(true);
    saved.rows[0].cells[3] = { ...saved.rows[0].cells[3], level: "none", is_custom: true };
    const update = vi.spyOn(apiModule, "updatePermissionMatrix").mockResolvedValueOnce(saved);
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Employee");
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Employee level" }), "none");
    expect(screen.getByRole("tab", { name: /^Employee/ })).toHaveTextContent("Employee (1)");
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(update).toHaveBeenCalledWith([{ key: "company.locations", role: "employee", level: "none", scope: "company" }]);
    expect(await screen.findByRole("status")).toHaveTextContent(/permissions saved/i);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(within(screen.getByRole("row", { name: /locations and branches/i })).getByText("Default: View only · Everyone")).toBeInTheDocument();
  });

  it("changes on several roles are kept while switching tabs", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const update = vi.spyOn(apiModule, "updatePermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Manager");
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Manager level" }), "operate");
    await openRole(user, "Employee");
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Employee level" }), "none");
    await user.click(screen.getByRole("button", { name: "Save 2 changes" }));
    expect(update.mock.calls[0][0]).toHaveLength(2);
  });

  it("changing a choice back to its value leaves nothing to save", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Manager");
    const level = screen.getByRole("combobox", { name: "Locations — Manager level" });
    await user.selectOptions(level, "operate");
    expect(screen.getByRole("button", { name: "Save 1 change" })).toBeEnabled();
    await user.selectOptions(level, "view");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("is read-only with no Save button for someone who may only view it", async () => {
    signIn("hr_admin", { "company.permissions": { level: "view", scope: "company", mode: "role" } });
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(false));
    renderPage();
    expect(await screen.findByText(/only the owner can change this/i)).toBeInTheDocument();
    expect(screen.queryAllByRole("combobox")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /save/i })).toBeNull();
    expect(screen.getByLabelText("Locations — HR Admin")).toHaveTextContent("Set up · Everyone");
  });

  it("shows the server's refusal message when Save is rejected", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const refusal = new AxiosError("Unprocessable", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 422,
      statusText: "Unprocessable",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: {
        error: {
          code: "validation_error",
          message: "You cannot change your own role's permissions.",
          details: null,
          request_id: "r1",
        },
      },
    });
    vi.spyOn(apiModule, "updatePermissionMatrix").mockRejectedValueOnce(refusal);
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Manager");
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Manager level" }), "operate");
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot change your own role's permissions.");
  });

  it("10.1b: no 'whose records' control for No access, and a short name with the detail beneath", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Employee");
    // Pay runs is No access for Employee: no scope control at all.
    expect(screen.queryByRole("combobox", { name: "Pay runs — Employee scope" })).toBeNull();
    const row = screen.getByRole("row", { name: /^Locations/ });
    expect(within(row).getByText("Locations and branches")).toHaveClass("text-caption");
    // Choosing No access removes the scope control; choosing access brings it back.
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Employee level" }), "none");
    expect(screen.queryByRole("combobox", { name: "Locations — Employee scope" })).toBeNull();
  });

  it("10.1b: every section uses the same column widths", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    const { container } = renderPage();
    await screen.findByRole("region", { name: "Company" });
    const widthsNow = () =>
      [...container.querySelectorAll("table")].map((tb) =>
        [...tb.querySelectorAll("col")].map((c) => c.className).join(","),
      );
    const company = widthsNow();
    await user.click(within(screen.getByRole("navigation", { name: "Permission modules" })).getByRole("button", { name: "Payroll" }));
    // 9A E1: one module at a time, every module's table laid out the same.
    expect(company).toHaveLength(1);
    expect(new Set([...company, ...widthsNow()])).toEqual(new Set(["w-1/2,w-1/4,w-1/4"]));
    expect(container.querySelector("table")).toHaveClass("table-fixed");
  });

  it("9A E2-E4: plain-words effect, search across modules, bulk-set a module", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Employee");
    const modules = screen.getByRole("navigation", { name: "Permission modules" });

    // E2: the grant is said in words, and changes with the choice.
    expect(screen.getByTestId("effect-company.locations")).toHaveTextContent(/^Employee: Can /);
    await user.selectOptions(screen.getByRole("combobox", { name: "Locations — Employee level" }), "none");
    expect(screen.getByTestId("effect-company.locations")).toHaveTextContent(
      "Employee: Cannot see or change locations.",
    );

    // E3: search finds a permission in another module without opening it.
    await user.type(within(modules).getByRole("searchbox", { name: "Search permissions" }), "pay run");
    expect(screen.getByRole("region", { name: /Search results/ })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Pay runs — Employee level" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Locations — Employee level" })).toBeNull();

    // E4: one choice sets every editable feature of the open module.
    await user.click(within(modules).getByRole("button", { name: "Company" }));
    await user.selectOptions(screen.getByLabelText(/Set every Company feature for Employee to/), "view");
    await user.click(screen.getByRole("button", { name: "Apply to all" }));
    expect(screen.getByRole("combobox", { name: "Locations — Employee level" })).toHaveValue("view");
  });

  it("10.1b: a changed feature can be put back to its default", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const update = vi.spyOn(apiModule, "updatePermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();
    await openRole(user, "Manager");
    await user.click(within(screen.getByRole("navigation", { name: "Permission modules" })).getByRole("button", { name: "Payroll" }));
    // Pay runs is stored as a custom grant for Manager (default: No access).
    await user.click(screen.getByRole("button", { name: "Reset Pay runs — Manager to default" }));
    expect(screen.getByRole("combobox", { name: "Pay runs — Manager level" })).toHaveValue("none");
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(update).toHaveBeenCalledWith([{ key: "payroll.runs", role: "manager", level: "none", scope: "team" }]);
    // An unchanged feature at its default offers no reset.
    expect(screen.queryByRole("button", { name: "Reset Locations — Manager to default" })).toBeNull();
  });
});
