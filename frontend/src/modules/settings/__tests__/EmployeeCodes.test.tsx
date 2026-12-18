import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { CompanyLocalePage } from "../pages/CompanyLocalePage";
import * as identityApi from "../../identity/api";
import type { CompanyResponse, CompanySetting } from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";

const COMPANY = { id: "c1", name: "Acme", code: "ACME", email: "a@x.test", industry: null, country: "IN", status: "active", created_at: "" } as CompanyResponse;

function setting(key: string, type: CompanySetting["type"], value: CompanySetting["value"], choices: string[] = []): CompanySetting {
  return { key, section: "employee_codes", label: key, description: "", type, choices, minimum: null, maximum: null, value, default: value, is_overridden: false, editable: true };
}

describe("Package 6.2: employee code format on Company and locale", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // The owner: the scenario is someone who may edit the code format.
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u1",
        email: "owner@acme.test",
        role: "owner",
        company_id: "c1",
        is_active: true,
        must_change_password: false,
        employee: null,
        permissions: [],
        grants: {},
      } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.spyOn(identityApi, "getMyCompany").mockResolvedValue(COMPANY);
    vi.spyOn(identityApi, "getCompanySettings").mockResolvedValue([
      setting("locale.timezone", "timezone", "Asia/Kolkata"),
      setting("hr.employee_code_prefix", "text", ""),
      setting("hr.employee_code_separator", "choice", "-", ["-", "/", "_", "none"]),
      setting("hr.employee_code_digits", "integer", 4),
    ]);
  });

  it("says plainly that existing codes do not change, and shows the format", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <CompanyLocalePage />
      </MemoryRouter>,
    );
    const section = await screen.findByRole("region", { name: "Employee codes" });
    expect(within(section).getByText("Existing employee codes will not change. This applies to new employees only.")).toBeInTheDocument();
    expect(within(section).getByText("Example: ACME-0001")).toBeInTheDocument();
    const inputs = within(section).getAllByRole("textbox");
    await user.type(inputs[0], "EMP");
    expect(within(section).getByText("Example: EMP-0001")).toBeInTheDocument();
  });
});
