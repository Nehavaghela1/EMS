import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PayrollTemplatesPage } from "../pages/PayrollTemplatesPage";
import * as payroll from "../../payroll/api";
import * as AuthContextModule from "../../../app/auth-context";

/**
 * UI-01 paired permission test. Both cases render the same page with the same network
 * data and the same role; only the grant level on the keys the page uses differs.
 * Editing a block, Set as default and Enable/Switch off are payroll.documents configure company.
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

/** Controls that change templates; every one is absent for view and present for configure.
 * The not-default Simple template is opened, so Set as default applies. */
const GATED: RegExp[] = [/^Edit /, /as default/i];

const PREVIEW: payroll.PayslipPreview = {
  kind: "payslip",
  layout: "simple",
  options: OPTIONS,
  blocks: ["header", "earnings"],
  has_logo: false,
  company_name: "Acme",
  address_lines: [],
  title: "Payslip",
  details: [],
  days_line: null,
  show_ytd: false,
  earnings: [{ name: "Basic", amount: "₹1.00", ytd: null }],
  deductions: [],
  gross_total: "₹1.00",
  deductions_total: "₹0.00",
  gross_ytd: null,
  deductions_ytd: null,
  net_label: "Total Net Pay",
  net_pay: "₹1.00",
  net_words: null,
  net_formula: "Gross Earnings - Total Deductions",
  reimbursements: null,
  employer_contributions: [],
  summary_rows: [],
  components: [],
};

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
  const list = await screen.findByRole("list", { name: "Regular payslip templates" });
  fireEvent.click(within(list).getByRole("button", { name: /Simple/ }));
  expect(await screen.findByRole("article", { name: "Payslip preview" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Download PDF preview" })).toBeInTheDocument();
}

describe("UI-01: PayrollTemplatesPage draws only what payroll.documents allows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(KINDS);
    vi.spyOn(payroll, "previewDocumentTemplate").mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
    vi.spyOn(payroll, "getPayslipPreviewData").mockResolvedValue(PREVIEW);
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
