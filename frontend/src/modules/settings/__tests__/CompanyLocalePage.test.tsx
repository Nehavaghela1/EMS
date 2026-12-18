import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { CompanyLocalePage } from "../pages/CompanyLocalePage";
import * as apiModule from "../../identity/api";
import type { CompanyResponse, CompanySetting } from "../../identity/api";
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

function setting(partial: Partial<CompanySetting> & Pick<CompanySetting, "key" | "value">): CompanySetting {
  return {
    section: "locale",
    label: partial.key,
    description: "",
    type: "choice",
    choices: [],
    minimum: null,
    maximum: null,
    default: partial.value,
    is_overridden: false,
    editable: true,
    ...partial,
  };
}

function settings(editable: boolean): CompanySetting[] {
  return [
    setting({ key: "locale.timezone", label: "Time zone", type: "timezone", value: "Asia/Kolkata", editable }),
    setting({
      key: "locale.date_format",
      label: "Date format",
      choices: ["DD/MM/YYYY", "YYYY-MM-DD"],
      value: "YYYY-MM-DD",
      default: "DD/MM/YYYY",
      is_overridden: true,
      editable,
    }),
    setting({ key: "attendance.weekend_days", label: "Weekend days", type: "weekdays", value: [6, 7], editable }),
    setting({ key: "leave.year_start_month", label: "Leave year starts in", type: "integer", value: 4, editable }),
    setting({
      key: "payroll.working_days_basis",
      label: "Payroll working days basis",
      choices: ["calendar_days", "working_days", "fixed_30"],
      value: "calendar_days",
      editable,
    }),
  ];
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/company"]}>
      <CompanyLocalePage />
    </MemoryRouter>,
  );
}

function load(editable = true) {
  vi.spyOn(apiModule, "getMyCompany").mockResolvedValueOnce(COMPANY);
  vi.spyOn(apiModule, "getCompanySettings").mockResolvedValueOnce(settings(editable));
}

describe("Package 2.3: CompanyLocalePage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn();
  });

  it("shows the company and each settings section with a heading and a description", async () => {
    load();
    renderPage();

    const company = await screen.findByRole("region", { name: "Company" });
    expect(within(company).getByLabelText("Company name")).toHaveValue("Acme Pvt Ltd");
    for (const title of ["Locale", "Work week", "Leave year", "Payroll"]) {
      expect(screen.getByRole("region", { name: title })).toBeInTheDocument();
    }
    expect(screen.getByLabelText("Leave year starts in")).toHaveValue("4");
    expect(screen.getByRole("checkbox", { name: "Saturday" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Monday" })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("shows the default under a changed setting, and only there", async () => {
    load();
    renderPage();

    const locale = await screen.findByRole("region", { name: "Locale" });
    expect(within(locale).getByText("Default: DD/MM/YYYY")).toBeInTheDocument();
    expect(screen.getAllByText(/^Default:/)).toHaveLength(1);
  });

  it("saves only what changed, settings and profile each to their own route", async () => {
    load();
    const updateSettings = vi
      .spyOn(apiModule, "updateCompanySettings")
      .mockResolvedValueOnce(settings(true));
    const updateProfile = vi
      .spyOn(apiModule, "updateMyCompany")
      .mockResolvedValueOnce({ ...COMPANY, city: "Mumbai" });
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("checkbox", { name: "Sunday" }));
    await user.selectOptions(screen.getByLabelText("Leave year starts in"), "1");
    const city = screen.getByLabelText("City");
    await user.clear(city);
    await user.type(city, "Mumbai");
    await user.click(screen.getByRole("button", { name: "Save 3 changes" }));

    expect(updateSettings).toHaveBeenCalledWith({
      "attendance.weekend_days": [6],
      "leave.year_start_month": 1,
    });
    expect(updateProfile).toHaveBeenCalledWith({ city: "Mumbai" });
    expect(await screen.findByRole("status")).toHaveTextContent(/settings saved/i);
  });

  it("puts a changed setting back to its default with null", async () => {
    load();
    const updateSettings = vi
      .spyOn(apiModule, "updateCompanySettings")
      .mockResolvedValueOnce(settings(true));
    const updateProfile = vi.spyOn(apiModule, "updateMyCompany");
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Use default" }));
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(updateSettings).toHaveBeenCalledWith({ "locale.date_format": null });
    expect(updateProfile).not.toHaveBeenCalled();
  });

  it("is read-only with no Save button when nothing may be changed", async () => {
    signIn("hr_admin", { "company.profile": { level: "view", scope: "own", mode: "role" } });
    load(false);
    renderPage();

    expect(await screen.findByText("Acme Pvt Ltd")).toBeInTheDocument();
    expect(screen.queryAllByRole("combobox")).toHaveLength(0);
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /save|use default/i })).toBeNull();
    expect(screen.getByText("Saturday, Sunday")).toBeInTheDocument();
  });

  it("shows the server's refusal message", async () => {
    load();
    const refusal = new AxiosError("Conflict", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 409,
      statusText: "Conflict",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: {
        error: {
          code: "conflict",
          message: "The leave year cannot change once leave balances or requests exist.",
          details: null,
          request_id: "r1",
        },
      },
    });
    vi.spyOn(apiModule, "updateCompanySettings").mockRejectedValueOnce(refusal);
    const user = userEvent.setup();
    renderPage();

    await user.selectOptions(await screen.findByLabelText("Leave year starts in"), "1");
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/leave year cannot change/i);
  });

  it("1.10/1.11: shows the notice periods and the two-step sign-in policy, and saves the policy", async () => {
    vi.spyOn(apiModule, "getMyCompany").mockResolvedValueOnce(COMPANY);
    vi.spyOn(apiModule, "getCompanySettings").mockResolvedValueOnce([
      ...settings(true),
      setting({ key: "hr.notice_period_days_l1", label: "Notice period, L1", type: "integer", value: 30, section: "notice_period" }),
      setting({ key: "security.mfa_policy", label: "Two-step sign-in", choices: ["optional", "required"], value: "optional", section: "security" }),
    ]);
    const update = vi.spyOn(apiModule, "updateCompanySettings").mockResolvedValueOnce(settings(true));
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByRole("heading", { name: "Notice periods" })).toBeInTheDocument();
    expect(screen.getByLabelText("Notice period, L1")).toHaveValue("30");
    expect(screen.getByRole("heading", { name: "Sign-in security" })).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Required for everyone" }));
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(update).toHaveBeenCalledWith({ "security.mfa_policy": "required" });
  });

  it("Employee payroll portal: picks the letters employees may download and sets the notice's end date", async () => {
    vi.spyOn(apiModule, "getMyCompany").mockResolvedValueOnce(COMPANY);
    vi.spyOn(apiModule, "getCompanySettings").mockResolvedValueOnce([
      setting({
        key: "payroll.portal_documents",
        label: "Letters employees can download",
        type: "choices",
        choices: ["salary_certificate", "revision_letter", "bonus_letter"],
        value: ["salary_certificate"],
        section: "payroll_portal",
      }),
      setting({ key: "payroll.portal_banner_until", label: "Show the notice until", type: "date", value: "", section: "payroll_portal" }),
    ]);
    const update = vi.spyOn(apiModule, "updateCompanySettings").mockResolvedValueOnce(settings(true));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/settings/payroll-portal"]}>
        <CompanyLocalePage title="Employee payroll portal" sections={["payroll_portal"]} showProfile={false} />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole("checkbox", { name: "Bonus letters" }));
    const until = screen.getByLabelText("Show the notice until");
    expect(until).toHaveAttribute("type", "date");
    await user.type(until, "2026-12-31");
    await user.click(screen.getByRole("button", { name: "Save 2 changes" }));
    expect(update).toHaveBeenCalledWith({
      "payroll.portal_documents": ["salary_certificate", "bonus_letter"],
      "payroll.portal_banner_until": "2026-12-31",
    });
  });
});
