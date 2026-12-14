import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { EmployeeFieldsPage } from "../pages/EmployeeFieldsPage";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";
import type { EmployeeField, EmployeeFieldLayout } from "../../hr/api";
import { defaultGrants } from "../../../test-utils/defaultGrants";

/** Work prompt 25: the employee fields screen. */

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

function field(key: string, label: string, section: string, extra: Partial<EmployeeField> = {}): EmployeeField {
  return {
    kind: "standard",
    key,
    id: null,
    label,
    section,
    display_order: 0,
    visible: true,
    mandatory: false,
    protected: false,
    field_type: null,
    options: null,
    is_active: true,
    ...extra,
  };
}

const LAYOUT: EmployeeFieldLayout = {
  sections: [
    { key: "basic", name: "Basic details", display_order: 0 },
    { key: "contact", name: "Contact", display_order: 1 },
  ],
  fields: [
    field("first_name", "First name", "basic", { protected: true, mandatory: true }),
    field("last_name", "Last name", "basic"),
    field("phone", "Phone", "contact"),
    field("personal_email", "Personal email", "contact"),
  ],
  custom_field_limit: 50,
};

describe("work prompt 25 employee fields", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("a protected field keeps its checkboxes, disabled, with the reason", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "getEmployeeFields").mockResolvedValue(LAYOUT);
    render(<MemoryRouter><EmployeeFieldsPage /></MemoryRouter>);
    const shown = await screen.findByRole("checkbox", { name: "Show First name" });
    expect(shown).toBeDisabled();
    expect(shown).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "First name is mandatory" })).toBeDisabled();
    expect(screen.getByText(/Always shown and required/)).toBeInTheDocument();
  });

  it("hiding a field also drops mandatory; ticking mandatory sends it", async () => {
    signIn("hr_admin");
    vi.spyOn(hrApi, "getEmployeeFields").mockResolvedValue(LAYOUT);
    const update = vi.spyOn(hrApi, "updateStandardField").mockResolvedValue(LAYOUT.fields[2]);
    render(<MemoryRouter><EmployeeFieldsPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("checkbox", { name: "Show Phone" }));
    expect(update).toHaveBeenCalledWith("phone", { visible: false, mandatory: false });
    await userEvent.click(screen.getByRole("checkbox", { name: "Last name is mandatory" }));
    expect(update).toHaveBeenCalledWith("last_name", { mandatory: true });
  });

  it("moving a field down sends the whole new order", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "getEmployeeFields").mockResolvedValue(LAYOUT);
    const order = vi.spyOn(hrApi, "writeFieldOrder").mockResolvedValue(LAYOUT);
    render(<MemoryRouter><EmployeeFieldsPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Move Phone down" }));
    expect(order).toHaveBeenCalledWith([
      { kind: "standard", key: "first_name", section: "basic" },
      { kind: "standard", key: "last_name", section: "basic" },
      { kind: "standard", key: "personal_email", section: "contact" },
      { kind: "standard", key: "phone", section: "contact" },
    ]);
  });

  it("adds a dropdown custom field with its options and section", async () => {
    signIn("owner");
    vi.spyOn(hrApi, "getEmployeeFields").mockResolvedValue(LAYOUT);
    const create = vi.spyOn(hrApi, "createCustomField").mockResolvedValue(LAYOUT.fields[1]);
    render(<MemoryRouter><EmployeeFieldsPage /></MemoryRouter>);
    await userEvent.type(await screen.findByRole("textbox", { name: "New field label" }), "Blood group");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Field type" }), "dropdown");
    expect(screen.getByRole("button", { name: "+ Add a field" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Options, separated by commas" }), "A+, O+");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Section" }), "contact");
    await userEvent.click(screen.getByRole("button", { name: "+ Add a field" }));
    expect(create).toHaveBeenCalledWith({
      label: "Blood group",
      field_type: "dropdown",
      section: "contact",
      mandatory: false,
      options: ["A+", "O+"],
    });
    expect(screen.getByText("0 of 50 custom fields used.")).toBeInTheDocument();
  });

  it("an employee may read the layout but changes nothing", async () => {
    signIn("employee");
    vi.spyOn(hrApi, "getEmployeeFields").mockResolvedValue(LAYOUT);
    render(<MemoryRouter><EmployeeFieldsPage /></MemoryRouter>);
    expect(await screen.findByRole("checkbox", { name: "Show Phone" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "+ Add a field" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Move/ })).toBeNull();
  });
});
