import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SettingsHomePage } from "../pages/SettingsHomePage";
import { SettingsBoxPage } from "../pages/SettingsBoxPage";
import * as engineApi from "../engine/api";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import type { EngineSetting, EngineSettings, EngineOverrides, HistoryEntry, EffectiveSettings } from "../engine/api";

/** Package 11: the settings grid, one box, overrides, history, and import. */

function signIn(role: AuthContextModule.UserRole = "owner") {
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

function setting(key: string, extra: Partial<EngineSetting> = {}): EngineSetting {
  return {
    key,
    section: "payroll",
    label: key,
    description: `About ${key}.`,
    type: "integer",
    choices: [],
    minimum: null,
    maximum: null,
    value: 1,
    default: 1,
    is_overridden: false,
    overridable: false,
    override_count: 0,
    editable: true,
    box: "payroll",
    page: "pay_basis",
    source: "default",
    choice_labels: {},
    consequence: {},
    allow_custom: false,
    override_scopes: [],
    depends_on: null,
    depends_on_values: [],
    is_active: true,
    inactive_reason: null,
    affects_pay: false,
    importable: true,
    last_changed_by: null,
    last_changed_at: null,
    ...extra,
  };
}

const PAY_RULE = setting("payroll.pay_day_rule", {
  label: "Pay day",
  type: "choice",
  choices: ["last_working_day", "day_of_next_month"],
  value: "day_of_next_month",
  default: "last_working_day",
  source: "company",
  consequence: {
    last_working_day: "Salary is paid on the last working day of the month.",
    day_of_next_month: "Salary is paid on a fixed day of the next month.",
  },
  last_changed_by: "Priya",
  last_changed_at: "2026-03-03T10:00:00Z",
});
const PAY_DAY = setting("payroll.pay_day_of_month", { label: "Day of the month", value: 7, default: 7 });
const ROUND = setting("payroll.raise_round_to", {
  label: "Round raises to",
  value: 100,
  default: 1,
  source: "company",
  affects_pay: true,
});
const WORKING_DAYS = setting("payroll.working_days_basis", {
  label: "Working days basis",
  type: "integer",
  value: 26,
  default: 26,
  overridable: true,
  override_scopes: ["location", "employee"],
  override_count: 1,
});
const PHOTO = setting("profile.photo_needs_approval", {
  label: "Photo needs approval",
  type: "boolean",
  value: false,
  default: false,
  box: "people",
  page: "profile_self_service",
  is_active: false,
  inactive_reason: "Only used when employees update their own photo.",
});

function engine(settings: EngineSetting[] = [PAY_RULE, PAY_DAY, ROUND, WORKING_DAYS, PHOTO]): EngineSettings {
  return {
    settings,
    boxes: [
      {
        id: "payroll",
        name: "Payroll",
        description: "When and how people are paid.",
        pages: [{ id: "pay_basis", name: "Pay basis", setting_count: 4 }],
        setting_count: 4,
        changed_count: 2,
      },
      {
        id: "people",
        name: "People",
        description: "Profiles and self-service.",
        pages: [{ id: "profile_self_service", name: "Profile and self-service", setting_count: 1 }],
        setting_count: 1,
        changed_count: 0,
      },
    ],
  };
}

function overrides(list: EngineOverrides["overrides"]): EngineOverrides {
  return { key: WORKING_DAYS.key, overrides: list, company_value: 26, company_source: "default" };
}

const CHENNAI = {
  id: "ov1",
  key: WORKING_DAYS.key,
  scope_type: "location" as const,
  scope_value: "loc-chennai",
  value: 22,
  note: "Six-day week site",
  scope_label: "Chennai office",
  set_by: "Priya",
  set_at: "2026-03-03T10:00:00Z",
};

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/settings" element={<SettingsHomePage />} />
          <Route path="/settings/box/:boxId" element={<SettingsBoxPage />} />
          <Route path="/settings/box/:boxId/:pageId" element={<SettingsBoxPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const row = (label: string) => screen.getByRole("article", { name: new RegExp(label) });

beforeEach(() => {
  vi.restoreAllMocks();
  signIn();
  vi.spyOn(engineApi, "getEngineSettings").mockResolvedValue(engine());
  vi.spyOn(engineApi, "getRecentChanges").mockResolvedValue([]);
});

describe("11 settings home", () => {
  it("is the chooser: links to each settings surface this person may open, and draws no box tile", async () => {
    renderAt("/settings");
    const areas = await screen.findByRole("region", { name: "Settings areas" });
    expect(within(areas).getAllByRole("link").map((t) => t.getAttribute("href"))).toEqual([
      "/settings/my",
      "/settings/team",
      "/settings/hr",
      "/settings/admin",
    ]);
    expect(screen.queryByRole("link", { name: /Payroll/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Settings boxes" })).not.toBeInTheDocument();
  });

  it("an employee is offered only My Settings", async () => {
    signIn("employee");
    renderAt("/settings");
    const areas = await screen.findByRole("region", { name: "Settings areas" });
    expect(within(areas).getAllByRole("link").map((t) => t.getAttribute("href"))).toEqual(["/settings/my"]);
  });

  it("search lists matching settings from the server, linking to the row", async () => {
    const search = vi.spyOn(engineApi, "searchSettings").mockResolvedValue([
      {
        key: PAY_RULE.key,
        label: "Pay day",
        description: "",
        box: "payroll",
        box_name: "Payroll",
        page: "pay_basis",
        page_name: "Pay basis",
      },
    ]);
    const user = userEvent.setup();
    renderAt("/settings");
    await screen.findByRole("region", { name: "Settings areas" });
    await user.type(screen.getByRole("searchbox", { name: "Search settings" }), "pay");
    const matches = await screen.findByRole("region", { name: "Matching settings" });
    expect(await within(matches).findByRole("link", { name: /Pay day/ })).toHaveAttribute(
      "href",
      "/settings/box/payroll/pay_basis#payroll.pay_day_rule",
    );
    expect(search).toHaveBeenCalledWith("pay");

    // Escape clears the search first, and the matches go away.
    await user.keyboard("{Escape}");
    expect(screen.getByRole("searchbox", { name: "Search settings" })).toHaveValue("");
    expect(screen.queryByRole("region", { name: "Matching settings" })).not.toBeInTheDocument();
  });

  it("'Only what we changed' lists the settings with a company value or an override", async () => {
    const user = userEvent.setup();
    renderAt("/settings");
    await user.click(await screen.findByRole("checkbox", { name: /Only what we changed \(3\)/ }));
    const list = screen.getByRole("region", { name: "Changed from default" });
    const labels = within(list).getAllByRole("link").map((l) => l.textContent);
    expect(labels).toHaveLength(3);
    expect(labels[0]).toContain("Pay day");
    expect(labels[2]).toContain("1 override");
  });

  it("says when nothing has changed", async () => {
    vi.spyOn(engineApi, "getEngineSettings").mockResolvedValue(engine([PAY_DAY]));
    const user = userEvent.setup();
    renderAt("/settings");
    await user.click(await screen.findByRole("checkbox", { name: /Only what we changed \(0\)/ }));
    expect(screen.getByText("Nothing changed yet")).toBeInTheDocument();
  });

  it("shows a load error with a retry that asks again", async () => {
    const get = vi
      .spyOn(engineApi, "getEngineSettings")
      .mockRejectedValueOnce(new Error("Network down"))
      .mockResolvedValue(engine());
    const user = userEvent.setup();
    renderAt("/settings");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Settings could not be loaded.");
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("region", { name: "Settings areas" })).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("lists recent changes with who made them", async () => {
    const entry: HistoryEntry = {
      at: "2026-03-03T10:00:00Z",
      actor: "Priya",
      action: "SETTINGS_UPDATED",
      key: PAY_RULE.key,
      label: "Pay day",
      box: "payroll",
      page: "pay_basis",
      scope_type: "company",
      scope_value: null,
      scope_label: null,
      old_value: "last_working_day",
      new_value: "day_of_next_month",
    };
    vi.spyOn(engineApi, "getRecentChanges").mockResolvedValue([entry]);
    renderAt("/settings");
    const recent = await screen.findByRole("region", { name: "Recently changed" });
    expect(within(recent).getByRole("link", { name: /Pay day/ })).toHaveTextContent("Priya");
  });
});

describe("11 one box", () => {
  it("shows each row's value, consequence, where it came from and who changed it", async () => {
    renderAt("/settings/box/payroll");
    const pay = await screen.findByRole("article", { name: /^Pay day/ });
    expect(within(pay).getByText("Salary is paid on a fixed day of the next month.")).toBeInTheDocument();
    expect(within(pay).getByText("Company value")).toBeInTheDocument();
    expect(within(pay).getByText(/Changed by Priya/)).toBeInTheDocument();
    expect(within(row("Day of the month")).getByText("System default")).toBeInTheDocument();
    // Only overridable settings offer overrides.
    expect(within(pay).queryByRole("button", { name: /Overrides for/ })).not.toBeInTheDocument();
    expect(within(row("Working days basis")).getByRole("button", { name: "Overrides for Working days basis (1)" })).toBeInTheDocument();
  });

  it("an inactive setting says why and cannot be changed", async () => {
    renderAt("/settings/box/people");
    const photo = await screen.findByRole("article", { name: /Photo needs approval/ });
    expect(within(photo).getByRole("note")).toHaveTextContent("Not in use: Only used when employees update their own photo.");
    expect(within(photo).queryByRole("button", { name: /^Change/ })).not.toBeInTheDocument();
  });

  it("a box this person cannot see is not available", async () => {
    renderAt("/settings/box/secret");
    expect(await screen.findByText("This box is not available")).toBeInTheDocument();
  });

  it("change and save sends the new value; Cancel keeps the old one", async () => {
    const put = vi.spyOn(engineApi, "setSettingValue").mockResolvedValue(engine([{ ...PAY_DAY, value: 10, source: "company" }]));
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("button", { name: "Change Day of the month" }));
    await user.click(within(row("Day of the month")).getByRole("button", { name: "Cancel" }));
    expect(put).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Change Day of the month" }));
    const input = within(row("Day of the month")).getByRole("spinbutton");
    await user.clear(input);
    await user.type(input, "10");
    await user.click(within(row("Day of the month")).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith(PAY_DAY.key, 10));
    expect(await within(row("Day of the month")).findByRole("status")).toHaveTextContent("Saved");
  });

  it("a setting that affects pay asks first, naming what changes and from when", async () => {
    vi.spyOn(engineApi, "getSettingImpact").mockResolvedValue({
      key: ROUND.key,
      affects_pay: true,
      applies_from: "2027-01-01",
      finalized_through: "2026-12-01",
      runs_awaiting_approval: 0,
      message: "It applies from the January 2027 pay run.",
    });
    const put = vi.spyOn(engineApi, "setSettingValue").mockResolvedValue(engine());
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("button", { name: "Reset Round raises to to the default, 1" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Round raises to changes from 100 to 1. It applies from the January 2027 pay run.");
    expect(put).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Save change" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith(ROUND.key, null));
  });

  it("bulk reset lists every selected setting with its default before resetting", async () => {
    const reset = vi.spyOn(engineApi, "resetSettings").mockResolvedValue(engine());
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("checkbox", { name: "Select Pay day for reset" }));
    await user.click(screen.getByRole("checkbox", { name: "Select Round raises to for reset" }));
    await user.click(screen.getByRole("button", { name: "Reset 2 selected to default" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Round raises to (1)");
    await user.click(within(dialog).getByRole("button", { name: "Reset to defaults" }));
    await waitFor(() => expect(reset).toHaveBeenCalledWith([PAY_RULE.key, ROUND.key]));
  });

  it("picking a person shows what they get and the rule that decided it", async () => {
    vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
      items: [{ id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "E001" }],
      total: 1,
    } as unknown as Awaited<ReturnType<typeof hrApi.listEmployees>>);
    const effective: EffectiveSettings = {
      employee_id: "e1",
      employee_name: "Asha Rao",
      settings: [
        {
          key: WORKING_DAYS.key,
          label: "Working days basis",
          box: "payroll",
          page: "pay_basis",
          value: 22,
          source: "override",
          scope_type: "location",
          scope_value: "loc-chennai",
          scope_label: "Chennai office",
          rule_explanation: "Chennai office (location) override, set by Priya on 3 March 2026",
          set_by: "Priya",
          set_at: "2026-03-03T10:00:00Z",
          also_matched: [],
          is_active: true,
        },
      ],
    };
    const get = vi.spyOn(engineApi, "getEffectiveSettings").mockResolvedValue(effective);
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.type(await screen.findByRole("combobox", { name: "Employee" }), "As");
    await user.click(await screen.findByRole("option", { name: /Asha Rao/ }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("e1"));
    const panel = await screen.findByTestId(`effective-${WORKING_DAYS.key}`);
    expect(panel).toHaveTextContent("Asha Rao gets 22");
    expect(panel).toHaveTextContent("Location override");
    expect(panel).toHaveTextContent("Chennai office (location) override, set by Priya on 3 March 2026");
  });
});

describe("11 overrides and history drawers", () => {
  it("lists overrides, removes one in one click, and Escape closes the drawer", async () => {
    vi.spyOn(engineApi, "getOverrides").mockResolvedValue(overrides([CHENNAI]));
    const remove = vi.spyOn(engineApi, "removeOverride").mockResolvedValue(overrides([]));
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("button", { name: "Overrides for Working days basis (1)" }));
    const drawer = await screen.findByRole("dialog", { name: /Overrides: Working days basis/ });
    expect(await within(drawer).findByText("Chennai office")).toBeInTheDocument();
    expect(within(drawer).getByText("“Six-day week site”")).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Remove override for Chennai office" }));
    await waitFor(() => expect(remove).toHaveBeenCalledWith(WORKING_DAYS.key, "ov1"));
    expect(await within(drawer).findByText("No overrides yet")).toBeInTheDocument();
    expect(within(drawer).getByText("Everyone gets the company value: 26.")).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /Overrides:/ })).not.toBeInTheDocument());
  });

  it("adds an override for a location with the chosen value", async () => {
    vi.spyOn(engineApi, "getOverrides").mockResolvedValue(overrides([]));
    vi.spyOn(identityApi, "listLocations").mockResolvedValue([
      { id: "loc-chennai", name: "Chennai office" },
    ] as unknown as Awaited<ReturnType<typeof identityApi.listLocations>>);
    const add = vi.spyOn(engineApi, "addOverride").mockResolvedValue(overrides([CHENNAI]));
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("button", { name: "Overrides for Working days basis (1)" }));
    const drawer = await screen.findByRole("dialog", { name: /Overrides: Working days basis/ });
    const place = await within(drawer).findByRole("combobox", { name: "Location" });
    await waitFor(() => expect(place).not.toBeDisabled());
    await user.selectOptions(place, "loc-chennai");
    const value = within(drawer).getByRole("spinbutton", { name: "Override value" });
    await user.clear(value);
    await user.type(value, "22");
    await user.click(within(drawer).getByRole("button", { name: "Add override" }));
    await waitFor(() =>
      expect(add).toHaveBeenCalledWith(WORKING_DAYS.key, {
        scope_type: "location",
        scope_value: "loc-chennai",
        value: 22,
        note: null,
      }),
    );
    const current = within(drawer).getByRole("region", { name: "Current overrides" });
    expect(await within(current).findByText("Chennai office")).toBeInTheDocument();
    expect(within(current).getByText("22")).toBeInTheDocument();
  });

  it("history shows each change, old to new, newest first", async () => {
    vi.spyOn(engineApi, "getSettingHistory").mockResolvedValue([
      {
        at: "2026-03-03T10:00:00Z",
        actor: "Priya",
        action: "SETTINGS_UPDATED",
        key: PAY_RULE.key,
        label: "Pay day",
        box: "payroll",
        page: "pay_basis",
        scope_type: "company",
        scope_value: null,
        scope_label: null,
        old_value: "last_working_day",
        new_value: "day_of_next_month",
      },
    ]);
    const user = userEvent.setup();
    renderAt("/settings/box/payroll");
    await user.click(await screen.findByRole("button", { name: "History of Pay day" }));
    const drawer = await screen.findByRole("dialog", { name: /History: Pay day/ });
    const changes = await within(drawer).findByRole("list", { name: "Changes" });
    const item = within(changes).getAllByRole("listitem")[0];
    expect(item).toHaveTextContent("Changed");
    expect(item).toHaveTextContent("Company value");
    expect(item).toHaveTextContent("Priya");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /History:/ })).not.toBeInTheDocument());
  });
});

describe("11 import", () => {
  it("previews a settings file, shows what is excluded, and applies only after confirming", async () => {
    const preview = vi.spyOn(engineApi, "previewSettingsImport").mockResolvedValue({
      rows: [
        {
          key: PAY_DAY.key,
          label: "Day of the month",
          box: "payroll",
          page: "pay_basis",
          current: 7,
          incoming: 10,
          action: "change",
          reason: null,
        },
        {
          key: "portal.contact_name",
          label: "Portal contact",
          box: "company",
          page: "portal",
          current: "A",
          incoming: "B",
          action: "excluded",
          reason: "This value describes one company and is not imported.",
        },
      ],
      change_count: 1,
      excluded_count: 1,
      error_count: 0,
    });
    const apply = vi.spyOn(engineApi, "applySettingsImport").mockResolvedValue({ applied: 1, skipped: 1 });
    const user = userEvent.setup();
    renderAt("/settings");
    await user.click(await screen.findByRole("button", { name: "Import" }));
    const drawer = await screen.findByRole("dialog", { name: /Import settings/ });
    const body = JSON.stringify({ format: "ems-pro-settings", version: 1, settings: { [PAY_DAY.key]: 10, "portal.contact_name": "B" } });
    const file = new File([body], "settings.json", { type: "application/json" });
    fireEvent.change(within(drawer).getByLabelText(/upload template file/i), { target: { files: [file] } });
    await user.click(within(drawer).getByRole("button", { name: /next: match columns/i }));
    await user.click(within(drawer).getByRole("button", { name: /next: preview data/i }));
    expect(await within(drawer).findByText("This value describes one company and is not imported.")).toBeInTheDocument();
    expect(preview).toHaveBeenCalledWith({ [PAY_DAY.key]: 10, "portal.contact_name": "B" });
    expect(apply).not.toHaveBeenCalled();
    await user.click(within(drawer).getByRole("button", { name: /import 1 rows/i }));
    await waitFor(() => expect(apply).toHaveBeenCalledWith({ [PAY_DAY.key]: 10, "portal.contact_name": "B" }));
  });
});

