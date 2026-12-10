import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { RolesPermissionsPage } from "../pages/RolesPermissionsPage";
import * as apiModule from "../../identity/api";
import type { CompanyRole, PermissionCell, PermissionMatrix } from "../../identity/api";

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

describe("Package 1.9: RolesPermissionsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("groups features by area with the four roles across the top", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    renderPage();

    const company = await screen.findByRole("region", { name: "Company" });
    expect(within(company).getByRole("rowheader", { name: "Locations and branches" })).toBeInTheDocument();
    expect(within(company).getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Feature",
      "Owner",
      "HR Admin",
      "Manager",
      "Employee",
    ]);
    const payroll = screen.getByRole("region", { name: "Payroll" });
    expect(within(payroll).getByRole("rowheader", { name: "Pay runs" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("shows the owner column as fixed text and offers only the server's scopes", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    renderPage();

    const row = await screen.findByRole("row", { name: /locations and branches/i });
    expect(within(row).queryByRole("combobox", { name: /owner level/i })).toBeNull();
    expect(within(row).getByLabelText("Locations and branches — Owner")).toHaveTextContent("Configure · Company");
    const scope = within(row).getByRole("combobox", { name: "Locations and branches — Employee scope" });
    expect(within(scope).getAllByRole("option").map((o) => o.textContent)).toEqual(["Own", "Team", "Company"]);
  });

  it("shows the default under a cell the company has changed", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    renderPage();

    const row = await screen.findByRole("row", { name: /pay runs/i });
    expect(within(row).getByText("Default: No access")).toBeInTheDocument();
    expect(within(row).getAllByText(/^Default:/)).toHaveLength(1);
  });

  it("sends only the changed cell on Save and shows the saved matrix", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const saved = matrix(true);
    saved.rows[0].cells[3] = { ...saved.rows[0].cells[3], level: "none", is_custom: true };
    const update = vi.spyOn(apiModule, "updatePermissionMatrix").mockResolvedValueOnce(saved);
    const user = userEvent.setup();
    renderPage();

    const level = await screen.findByRole("combobox", { name: "Locations and branches — Employee level" });
    await user.selectOptions(level, "none");
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));

    expect(update).toHaveBeenCalledWith([
      { key: "company.locations", role: "employee", level: "none", scope: "company" },
    ]);
    expect(await screen.findByRole("status")).toHaveTextContent(/permissions saved/i);
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    const row = screen.getByRole("row", { name: /locations and branches/i });
    expect(within(row).getByText("Default: View · Company")).toBeInTheDocument();
  });

  it("changing a cell back to its value leaves nothing to save", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(true));
    const user = userEvent.setup();
    renderPage();

    const level = await screen.findByRole("combobox", { name: "Locations and branches — Manager level" });
    await user.selectOptions(level, "operate");
    expect(screen.getByRole("button", { name: "Save 1 change" })).toBeEnabled();
    await user.selectOptions(level, "view");
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("is read-only with no Save button for someone who may only view it", async () => {
    vi.spyOn(apiModule, "getPermissionMatrix").mockResolvedValueOnce(matrix(false));
    renderPage();

    expect(await screen.findByText(/only the owner can change it/i)).toBeInTheDocument();
    expect(screen.queryAllByRole("combobox")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /save/i })).toBeNull();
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

    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Locations and branches — Manager level" }),
      "operate",
    );
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot change your own role's permissions.");
  });
});
