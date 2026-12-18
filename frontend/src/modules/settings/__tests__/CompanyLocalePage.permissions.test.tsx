import { render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { CompanyLocalePage } from "../pages/CompanyLocalePage";
import * as apiModule from "../../identity/api";
import type { CompanyResponse, CompanySetting } from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the company.profile grant differs. The company profile
 * is saved by PUT /companies/me (company.profile operate company). The registry
 * settings carry the server's own per-setting `editable` verdict, identical in both
 * cases here (false), so what changes between A and B is the profile block and Save.
 */

type Level = "view" | "configure";

const COMPANY: CompanyResponse = {
  id: "c1",
  name: "Acme Pvt Ltd",
  code: "ACME",
  email: "hr@acme.test",
  industry: null,
  country: "IN",
  status: "active",
  address: "12 MG Road",
  city: "Pune",
  state: "Maharashtra",
  pincode: "411001",
  created_at: "2026-01-01T00:00:00Z",
};

const SETTINGS: CompanySetting[] = [
  {
    key: "locale.timezone",
    section: "locale",
    label: "Time zone",
    description: "",
    type: "timezone",
    choices: [],
    minimum: null,
    maximum: null,
    value: "Asia/Kolkata",
    default: "Asia/Kolkata",
    is_overridden: false,
    editable: false,
  },
];

/** Controls that change the company; every one is absent for view and present for configure. */
const GATED_BUTTONS: RegExp[] = [/add|create|edit|delete|save/i];

function signIn(level: Level) {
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
      grants: { "company.profile": { level, scope: "company", mode: "role" } },
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

async function renderAs(level: Level) {
  signIn(level);
  render(
    <MemoryRouter initialEntries={["/settings/company"]}>
      <CompanyLocalePage />
    </MemoryRouter>,
  );
  const company = await screen.findByRole("region", { name: "Company" });
  expect(within(company).getByText("Company name")).toBeInTheDocument();
  return company;
}

describe("UI-01: CompanyLocalePage draws only what company.profile allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(apiModule, "getMyCompany").mockResolvedValue(COMPANY);
    vi.spyOn(apiModule, "getCompanySettings").mockResolvedValue(SETTINGS);
  });

  it("A: view grant shows the profile as text, with no inputs and no Save", async () => {
    const company = await renderAs("view");
    for (const name of GATED_BUTTONS) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(within(company).queryAllByRole("textbox")).toHaveLength(0);
    expect(within(company).getByText("Acme Pvt Ltd")).toBeInTheDocument();
  });

  it("B: configure grant shows the profile inputs and Save", async () => {
    const company = await renderAs("configure");
    for (const name of GATED_BUTTONS) expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
    expect(within(company).getAllByRole("textbox").length).toBeGreaterThan(0);
    expect(within(company).getByLabelText("Company name")).toHaveValue("Acme Pvt Ltd");
  });
});
