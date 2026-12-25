import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { PayrollTemplatesPage } from "../pages/PayrollTemplatesPage";
import * as payroll from "../../payroll/api";
import * as AuthContextModule from "../../../app/auth-context";
import { INDIA_LOCALE } from "../../../test-utils/locale";

/**
 * Package 19 (S53–S58): the template list beside a live preview, edited by clicking the
 * preview's blocks. The network layer is mocked; the preview's figures are whatever the
 * server sends (Rule 13), so the fixture's total deliberately is not the sum of its lines.
 */

const BLOCKS = ["header", "details", "earnings", "deductions", "net_pay", "signature", "footer"];

const PAYSLIP_OPTIONS: payroll.DocumentOptions = {
  show_logo: true,
  logo_size: 56,
  show_address: true,
  accent_color: "#2563eb",
  font_size: "8.5",
  footer_text: "",
  show_signature: false,
  signature_image: null,
  closing_salutation: "",
  signer_name: "",
  signer_title: "",
  show_designation: true,
  show_ytd: true,
  show_bank_account: true,
  show_net_in_words: true,
  blocks: BLOCKS,
  block_order: BLOCKS.join(","),
  hidden_components: "",
};

const LETTER_OPTIONS: payroll.DocumentOptions = {
  show_logo: true,
  logo_size: 56,
  show_address: true,
  accent_color: "#2563eb",
  footer_text: "",
  show_signature: true,
  signature_image: null,
  closing_salutation: "Sincerely,",
  signer_name: "",
  signer_title: "",
  show_annual_column: true,
  title: "Salary Revision Letter",
  intro_text: "Dear {{ employee.full_name }},",
  closing_text: "",
};

function layout(key: string, label: string, options: payroll.DocumentOptions, isDefault = false): payroll.DocumentLayout {
  return {
    layout: key,
    label,
    description: `${label} layout.`,
    is_default: isDefault,
    is_custom: false,
    options,
    updated_at: null,
    name: label,
    version: 1,
  };
}

function kinds(): payroll.DocumentKind[] {
  return [
    {
      kind: "payslip",
      label: "Regular payslip",
      group: "payslip",
      description: "The monthly payslip.",
      default_layout: "standard",
      employee_download: null,
      fields: [],
      default_options: PAYSLIP_OPTIONS,
      layouts: [
        layout("standard", "Standard", PAYSLIP_OPTIONS, true),
        layout("professional", "Professional", PAYSLIP_OPTIONS),
        layout("simple", "Simple", PAYSLIP_OPTIONS),
      ],
    },
    {
      kind: "revision_letter",
      label: "Salary revision letter",
      group: "letter",
      description: "Tells an employee about a change to their salary.",
      default_layout: "standard",
      employee_download: false,
      enabled: true,
      fields: [{ name: "employee.full_name", description: "Full name", sample: "Asha Rao" }],
      default_options: LETTER_OPTIONS,
      layouts: [layout("standard", "Standard", LETTER_OPTIONS, true), layout("modern", "Modern", LETTER_OPTIONS)],
    },
  ];
}

function previewData(over: Partial<payroll.PayslipPreview> = {}): payroll.PayslipPreview {
  return {
    kind: "payslip",
    layout: "standard",
    options: PAYSLIP_OPTIONS,
    blocks: BLOCKS,
    has_logo: true,
    company_name: "Acme Pvt Ltd",
    address_lines: ["12 Example Road", "Pune 411001"],
    title: "Payslip for the month of December 2026",
    details: [{ label: "Employee Name", value: "Asha Rao" }],
    days_line: "Paid days: 28 | LOP days: 3",
    show_ytd: false,
    earnings: [
      { name: "Basic", amount: "₹100.00", ytd: null },
      { name: "Special Allowance", amount: "₹200.00", ytd: null },
    ],
    deductions: [{ name: "Provident Fund", amount: "₹10.00", ytd: null }],
    gross_total: "₹999.00",
    deductions_total: "₹10.00",
    gross_ytd: null,
    deductions_ytd: null,
    net_label: "Total Net Pay",
    net_pay: "₹989.00",
    net_words: "Indian Rupee Nine Hundred Eighty Nine Only",
    net_formula: "Gross Earnings - Total Deductions",
    reimbursements: null,
    employer_contributions: [],
    summary_rows: [],
    components: [
      { code: "BASIC", name: "Basic", type: "earning", shown: true },
      { code: "SPL", name: "Special Allowance", type: "earning", shown: true },
      { code: "PF", name: "Provident Fund", type: "deduction", shown: true },
    ],
    ...over,
  };
}

function signIn(role: "owner" | "hr_admin", level: "view" | "configure" = "configure") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      locale: INDIA_LOCALE,
      id: "u1",
      email: "hr@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: { "payroll.documents": { level, scope: "company", mode: "role" } },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <PayrollTemplatesPage />
    </MemoryRouter>,
  );
}

function refusal(message: string, status = 422): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("refused", "ERR_BAD_REQUEST", undefined, undefined, {
    status,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "validation_error", message, details: null, request_id: "r1" } },
  });
}

async function preview() {
  return screen.findByRole("article", { name: "Payslip preview" });
}

async function openBlock(user: ReturnType<typeof userEvent.setup>, name: string) {
  await user.click(within(await preview()).getByRole("button", { name }));
}

describe("Settings → Payroll → Payslip and letter templates", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn("hr_admin");
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(kinds());
    vi.spyOn(payroll, "getPayslipPreviewData").mockResolvedValue(previewData());
    vi.spyOn(payroll, "previewDocumentTemplate").mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
    URL.createObjectURL = vi.fn(() => "blob:preview");
    URL.revokeObjectURL = vi.fn();
  });

  it("lists the templates beside a live preview of the default one", async () => {
    renderPage();
    const list = await screen.findByRole("list", { name: "Regular payslip templates" });
    const items = within(list).getAllByRole("button");
    expect(items.map((b) => b.textContent)).toEqual([
      expect.stringContaining("Standard"),
      expect.stringContaining("Professional"),
      expect.stringContaining("Simple"),
    ]);
    expect(within(items[0]).getByText("Default")).toBeInTheDocument();
    expect(items[0]).toHaveAttribute("aria-current", "true");
    const sheet = await preview();
    expect(within(sheet).getByText("Acme Pvt Ltd")).toBeInTheDocument();
    expect(payroll.getPayslipPreviewData).toHaveBeenCalledWith("payslip", "standard", {});
    // S53: the old shape (a grid of layout cards with Edit buttons) is gone.
    expect(screen.queryByRole("button", { name: /^Edit Regular payslip/ })).toBeNull();
  });

  it("every figure on the preview is the server's: nothing is added up on screen (Rule 13)", async () => {
    renderPage();
    const sheet = await preview();
    expect(within(sheet).getByText("₹999.00")).toBeInTheDocument();
    expect(within(sheet).queryByText("₹300.00")).toBeNull();
    expect(within(sheet).getByText("₹989.00")).toBeInTheDocument();
    expect(within(sheet).getByText("Indian Rupee Nine Hundred Eighty Nine Only")).toBeInTheDocument();
  });

  it("the blocks are drawn in the order the server returns", async () => {
    vi.spyOn(payroll, "getPayslipPreviewData").mockResolvedValue(
      previewData({ blocks: ["net_pay", "header", "earnings"] }),
    );
    renderPage();
    const sheet = await preview();
    const regions = within(sheet).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
    expect(regions).toEqual(["Edit net pay", "Edit header", "Edit earnings table"]);
  });

  it("clicking the header edits the header; the preview redraws and Save sends only the change", async () => {
    const user = userEvent.setup();
    const save = vi.spyOn(payroll, "saveDocumentTemplate").mockResolvedValue(kinds()[0]);
    renderPage();
    await openBlock(user, "Edit header");
    const editor = screen.getByRole("dialog", { name: "Header settings" });
    await user.click(within(editor).getByRole("switch", { name: "Company logo" }));
    await waitFor(() =>
      expect(payroll.getPayslipPreviewData).toHaveBeenLastCalledWith("payslip", "standard", { show_logo: false }),
    );
    expect(save).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("payslip", "standard", { show_logo: false });
    expect(await screen.findByRole("status")).toHaveTextContent("Regular payslip – Standard saved.");
  });

  it("a block's settings take the focus, and Escape closes them back onto the block", async () => {
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "Edit header");
    const editor = screen.getByRole("dialog", { name: "Header settings" });
    expect(within(editor).getByRole("switch", { name: "Company logo" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Header settings" })).toBeNull();
    await waitFor(() => expect(within(screen.getByRole("article", { name: "Payslip preview" })).getByRole("button", { name: "Edit header" })).toHaveFocus());
  });

  it("clicking the earnings table chooses which components print", async () => {
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "Edit earnings table");
    const editor = screen.getByRole("dialog", { name: "Earnings table settings" });
    expect(within(editor).queryByRole("checkbox", { name: /Provident Fund/ })).toBeNull();
    await user.click(within(editor).getByRole("checkbox", { name: /Special Allowance/ }));
    await waitFor(() =>
      expect(payroll.getPayslipPreviewData).toHaveBeenLastCalledWith("payslip", "standard", {
        hidden_components: "SPL",
      }),
    );
  });

  it("clicking the footer edits the footer text", async () => {
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "Edit footer");
    await user.type(within(screen.getByRole("dialog", { name: "Footer settings" })).getByLabelText("Footer text"), "Ask HR");
    await waitFor(() =>
      expect(payroll.getPayslipPreviewData).toHaveBeenLastCalledWith("payslip", "standard", { footer_text: "Ask HR" }),
    );
  });

  it("a block moves down, and a block left off can be put back", async () => {
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "Edit header");
    await user.click(screen.getByRole("button", { name: "Move down" }));
    await waitFor(() =>
      expect(payroll.getPayslipPreviewData).toHaveBeenLastCalledWith("payslip", "standard", {
        block_order: "details,header,earnings,deductions,net_pay,signature,footer",
      }),
    );
    vi.mocked(payroll.getPayslipPreviewData).mockResolvedValue(
      previewData({ blocks: BLOCKS.filter((b) => b !== "footer") }),
    );
    await openBlock(user, "Edit footer");
    await user.click(screen.getByRole("button", { name: "Leave this block off" }));
    const off = await screen.findByLabelText("Blocks left off");
    expect(within(off).getByRole("button", { name: "Put back footer" })).toBeInTheDocument();
    expect(vi.mocked(payroll.getPayslipPreviewData).mock.lastCall?.[2]).toMatchObject({
      blocks: BLOCKS.filter((b) => b !== "footer"),
    });
  });

  it("a real PDF preview downloads before saving, with the unsaved change", async () => {
    const user = userEvent.setup();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const save = vi.spyOn(payroll, "saveDocumentTemplate");
    renderPage();
    await openBlock(user, "Edit header");
    await user.click(screen.getByRole("switch", { name: "Company address" }));
    await user.click(screen.getByRole("button", { name: "Download PDF preview" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(payroll.previewDocumentTemplate).toHaveBeenCalledWith("payslip", "standard", { show_address: false });
    expect(save).not.toHaveBeenCalled();
  });

  it("a template is named; the name is saved but never sent to the preview", async () => {
    const user = userEvent.setup();
    const save = vi.spyOn(payroll, "saveDocumentTemplate").mockResolvedValue(kinds()[0]);
    renderPage();
    await preview();
    const drawn = vi.mocked(payroll.getPayslipPreviewData).mock.calls.length;
    const name = screen.getByLabelText("Template name");
    await user.clear(name);
    await user.type(name, "Head office");
    // The preview redraws after the change; the name is never part of what it draws.
    await waitFor(() => expect(vi.mocked(payroll.getPayslipPreviewData).mock.calls.length).toBeGreaterThan(drawn));
    expect(vi.mocked(payroll.getPayslipPreviewData).mock.calls.map((c) => c[2])).not.toContainEqual(
      expect.objectContaining({ name: expect.anything() }),
    );
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("payslip", "standard", { name: "Head office" });
  });

  it("Set as default sends the kind and layout and says so", async () => {
    const user = userEvent.setup();
    const updated = kinds()[0];
    updated.layouts = updated.layouts.map((l) => ({ ...l, is_default: l.layout === "simple" }));
    const setDefault = vi.spyOn(payroll, "setDefaultDocumentTemplate").mockResolvedValue(updated);
    renderPage();
    await user.click(within(await screen.findByRole("list", { name: "Regular payslip templates" })).getByRole("button", { name: /Simple/ }));
    await user.click(screen.getByRole("button", { name: "Set as default" }));
    expect(setDefault).toHaveBeenCalledWith("payslip", "simple");
    expect(await screen.findByRole("status")).toHaveTextContent("Simple is now the default regular payslip.");
  });

  it("leaving a template with unsaved changes asks first", async () => {
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "Edit header");
    await user.click(screen.getByRole("switch", { name: "Company logo" }));
    const list = screen.getByRole("list", { name: "Regular payslip templates" });
    await user.click(within(list).getByRole("button", { name: /Professional/ }));
    expect(screen.getByText("Leave without saving?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Leave without saving" }));
    await waitFor(() =>
      expect(payroll.getPayslipPreviewData).toHaveBeenLastCalledWith("payslip", "professional", {}),
    );
  });

  it("Reset asks first, then resets on the server", async () => {
    const user = userEvent.setup();
    const reset = vi.spyOn(payroll, "resetDocumentTemplate").mockResolvedValue(kinds()[0]);
    renderPage();
    await openBlock(user, "Edit header");
    await user.click(screen.getByRole("switch", { name: "Company logo" }));
    await user.click(screen.getByRole("button", { name: "Reset to starting values" }));
    expect(reset).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Reset" }));
    expect(reset).toHaveBeenCalledWith("payslip", "standard");
    expect(await screen.findByRole("status")).toHaveTextContent("is back to its starting values");
  });

  it("the server's refusal shows and the changes stay", async () => {
    const user = userEvent.setup();
    vi.spyOn(payroll, "saveDocumentTemplate").mockRejectedValue(refusal("Type size must be at most 12."));
    renderPage();
    await openBlock(user, "Edit header");
    await user.click(screen.getByRole("switch", { name: "Company logo" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Type size must be at most 12.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("a preview that cannot be drawn says so and can be tried again", async () => {
    const user = userEvent.setup();
    const data = vi.spyOn(payroll, "getPayslipPreviewData").mockRejectedValueOnce(refusal("Server busy.", 500));
    renderPage();
    expect(await screen.findByText(/The preview could not be drawn: Server busy./)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await preview()).toBeInTheDocument();
    expect(data).toHaveBeenCalledTimes(2);
  });

  it("points to the override engine for assigning templates", async () => {
    renderPage();
    await preview();
    expect(screen.getByRole("link", { name: "Payslip template settings" })).toHaveAttribute(
      "href",
      "/settings/box/payroll_documents/payslip_templates",
    );
  });

  it("a letter: a merge field goes into the paragraph being edited", async () => {
    const user = userEvent.setup();
    const save = vi.spyOn(payroll, "saveDocumentTemplate").mockResolvedValue(kinds()[1]);
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Document"), "revision_letter");
    expect(await screen.findByTitle("Template preview")).toHaveAttribute("src", "blob:preview");
    const closing = screen.getByLabelText("Closing paragraph");
    await user.click(closing);
    await user.type(closing, "Regards to ");
    await user.click(screen.getByRole("button", { name: "employee.full_name" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("revision_letter", "standard", {
      closing_text: "Regards to {{ employee.full_name }}",
    });
  });

  it("a letter: a signature that is not a PNG or JPEG is refused before it is sent", async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Document"), "revision_letter");
    await user.upload(screen.getByLabelText("Signature image"), new File(["x"], "sign.gif", { type: "image/gif" }));
    expect(screen.getByRole("alert")).toHaveTextContent("The signature must be a PNG or JPEG image.");
  });

  it("a switched-off letter shows Enable now, and the button switches it on", async () => {
    const user = userEvent.setup();
    const list = kinds();
    list[1].enabled = false;
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(list);
    const enable = vi.spyOn(payroll, "setDocumentEnabled").mockResolvedValue({ ...kinds()[1], enabled: true });
    renderPage();
    const select = await screen.findByLabelText("Document");
    expect(within(select).getByRole("option", { name: "Salary revision letter (off)" })).toBeInTheDocument();
    await user.selectOptions(select, "revision_letter");
    expect(screen.getByRole("note")).toHaveTextContent("Salary revision letter is switched off");
    await user.click(screen.getByRole("button", { name: "Enable now" }));
    expect(enable).toHaveBeenCalledWith("revision_letter", true);
    expect(await screen.findByRole("status")).toHaveTextContent("Salary revision letter is switched on.");
  });

  it("someone who may only view sees the templates and preview but no change controls", async () => {
    signIn("hr_admin", "view");
    const user = userEvent.setup();
    renderPage();
    await openBlock(user, "View header settings");
    for (const name of ["Save", "Set as default", "Reset to starting values", "Move down", "Leave this block off"]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
    }
    expect(screen.queryByLabelText("Template name")).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Edit / })).toBeNull();
    expect(screen.getByRole("button", { name: "Download PDF preview" })).toBeInTheDocument();
  });
});
