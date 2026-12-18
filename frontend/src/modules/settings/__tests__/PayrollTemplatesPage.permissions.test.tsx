import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollTemplatesPage } from "../pages/PayrollTemplatesPage";
import * as payroll from "../../payroll/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the grant level on the keys the page uses differs.
 * Edit, Set as default and Enable/Switch off are payroll.documents configure company.
 */

type Level = "view" | "configure";

const OPTIONS: payroll.DocumentOptions = { show_logo: true, show_address: true, show_ytd: true };

function layout(key: string, label: string, isDefault: boolean): payroll.DocumentLayout {
  return { layout: key, label, description: `${label} layout.`, is_default: isDefault, is_custom: false, options: OPTIONS, updated_at: null };
}

const KINDS: payroll.DocumentKind[] = [
  {
    kind: "payslip",
    label: "Regular payslip",
    group: "payslip",
    description: "The monthly payslip.",
    default_layout: "standard",
    employee_download: null,
    fields: [],
    default_options: OPTIONS,
    layouts: [layout("standard", "Standard", true), layout("simple", "Simple", false)],
  },
];

/** Controls that change templates; every one is absent for view and present for configure. */
const GATED: RegExp[] = [/add|create|edit|delete|save/i, /as default/i];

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
      grants: { "payroll.documents": { level, scope: "company", mode: "role" } },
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
    <MemoryRouter>
      <PayrollTemplatesPage />
    </MemoryRouter>,
  );
  expect(await screen.findByRole("heading", { name: "Regular payslip" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Preview Regular payslip – Standard" })).toBeInTheDocument();
}

describe("UI-01: PayrollTemplatesPage draws only what payroll.documents allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(KINDS);
    vi.spyOn(payroll, "previewDocumentTemplate").mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
  });

  it("A: view grant shows the layouts with no change controls", async () => {
    await renderAs("view");
    for (const name of GATED) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("B: configure grant shows the change controls", async () => {
    await renderAs("configure");
    for (const name of GATED) expect((await screen.findAllByRole("button", { name })).length).toBeGreaterThan(0);
  });
});
