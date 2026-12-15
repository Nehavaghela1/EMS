import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { PayrollTemplatesPage } from "../pages/PayrollTemplatesPage";
import * as payroll from "../../payroll/api";
import * as AuthContextModule from "../../../app/auth-context";
import { INDIA_LOCALE } from "../../../test-utils/locale";

const PAYSLIP_OPTIONS: payroll.DocumentOptions = {
  show_logo: true,
  logo_size: 56,
  show_address: true,
  accent_color: "#2563eb",
  footer_text: "",
  show_signature: false,
  signature_image: null,
  closing_salutation: "",
  signer_name: "",
  signer_title: "",
  show_designation: true,
  show_ytd: true,
  show_bank_account: true,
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
  return { layout: key, label, description: `${label} layout.`, is_default: isDefault, is_custom: false, options, updated_at: null };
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
      fields: [{ name: "employee.full_name", description: "Full name", sample: "Asha Rao" }],
      default_options: LETTER_OPTIONS,
      layouts: [layout("standard", "Standard", LETTER_OPTIONS, true), layout("modern", "Modern", LETTER_OPTIONS)],
    },
  ];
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

async function openKind(user: ReturnType<typeof userEvent.setup>, label: string) {
  const menu = await screen.findByRole("navigation", { name: "Template types" });
  await user.click(within(menu).getByRole("button", { name: new RegExp(`^${label}`) }));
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

describe("Settings → Payroll → Payslip and letter templates", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn("hr_admin");
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(kinds());
    vi.spyOn(payroll, "previewDocumentTemplate").mockResolvedValue(new Blob(["%PDF"], { type: "application/pdf" }));
    URL.createObjectURL = vi.fn(() => "blob:preview");
    URL.revokeObjectURL = vi.fn();
  });

  it("a left menu lists payslips and letter templates; the first one opens", async () => {
    renderPage();
    const payslips = await screen.findByRole("list", { name: "Regular payslip layouts" });
    const standard = within(payslips).getByRole("listitem", { name: "Standard" });
    expect(within(standard).getByText("Default")).toBeInTheDocument();
    expect(within(within(payslips).getByRole("listitem", { name: "Simple" })).queryByText("Default")).toBeNull();
    expect(screen.queryByRole("list", { name: "Salary revision letter layouts" })).toBeNull();
    await openKind(userEvent.setup(), "Salary revision letter");
    expect(screen.getByRole("list", { name: "Salary revision letter layouts" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "HR only" })).toHaveAttribute("href", "/settings/payroll-portal");
  });

  it("Set as default sends the kind and layout and says so", async () => {
    const user = userEvent.setup();
    const updated = kinds()[0];
    updated.layouts = updated.layouts.map((l) => ({ ...l, is_default: l.layout === "simple" }));
    const setDefault = vi.spyOn(payroll, "setDefaultDocumentTemplate").mockResolvedValue(updated);
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Set Simple as default Regular payslip" }));
    expect(setDefault).toHaveBeenCalledWith("payslip", "simple");
    expect(await screen.findByRole("status")).toHaveTextContent("Simple is now the default regular payslip.");
    const simple = within(screen.getByRole("list", { name: "Regular payslip layouts" })).getByRole("listitem", { name: "Simple" });
    expect(within(simple).getByText("Default")).toBeInTheDocument();
  });

  it("the editor previews unsaved changes and saves only what changed", async () => {
    const user = userEvent.setup();
    const save = vi.spyOn(payroll, "saveDocumentTemplate").mockResolvedValue(kinds()[0]);
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Edit Regular payslip – Professional" }));
    const dialog = screen.getByRole("dialog", { name: "Regular payslip – Professional" });
    expect(await within(dialog).findByTitle("Template preview")).toHaveAttribute("src", "blob:preview");
    await user.click(within(dialog).getByRole("switch", { name: "Year-to-date column" }));
    await waitFor(() =>
      expect(payroll.previewDocumentTemplate).toHaveBeenLastCalledWith("payslip", "professional", { show_ytd: false }),
    );
    await user.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("payslip", "professional", { show_ytd: false });
    expect(await screen.findByRole("status")).toHaveTextContent("Regular payslip – Professional saved.");
  });

  it("a merge field goes into the paragraph being edited", async () => {
    const user = userEvent.setup();
    const save = vi.spyOn(payroll, "saveDocumentTemplate").mockResolvedValue(kinds()[1]);
    renderPage();
    await openKind(user, "Salary revision letter");
    await user.click(screen.getByRole("button", { name: "Edit Salary revision letter – Modern" }));
    const closing = screen.getByLabelText("Closing paragraph");
    await user.click(closing);
    await user.type(closing, "Regards to ");
    await user.click(screen.getByRole("button", { name: "employee.full_name" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("revision_letter", "modern", {
      closing_text: "Regards to {{ employee.full_name }}",
    });
  });

  it("the server's refusal shows in the editor and nothing closes", async () => {
    const user = userEvent.setup();
    vi.spyOn(payroll, "saveDocumentTemplate").mockRejectedValue(refusal("Unknown field {{ employee.salary }}."));
    renderPage();
    await openKind(user, "Salary revision letter");
    await user.click(screen.getByRole("button", { name: "Edit Salary revision letter – Standard" }));
    await user.type(screen.getByLabelText("Opening paragraph"), " {{{{ employee.salary }}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Unknown field {{ employee.salary }}.")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Salary revision letter – Standard" })).toBeInTheDocument();
  });

  it("Close with unsaved changes asks first; Close without saving leaves the editor", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Edit Regular payslip – Standard" }));
    await user.click(screen.getByRole("switch", { name: "Company logo" }));
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.getByText("Close without saving?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close without saving" }));
    expect(screen.queryByRole("dialog", { name: "Regular payslip – Standard" })).toBeNull();
  });

  it("Close with nothing changed leaves straight away", async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Edit Regular payslip – Standard" }));
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog", { name: "Regular payslip – Standard" })).toBeNull();
  });

  it("Reset to original asks first, then resets on the server", async () => {
    const user = userEvent.setup();
    const reset = vi.spyOn(payroll, "resetDocumentTemplate").mockResolvedValue(kinds()[0]);
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Edit Regular payslip – Standard" }));
    await user.click(screen.getByRole("switch", { name: "Company logo" }));
    await user.click(screen.getByRole("button", { name: "Reset to original" }));
    expect(reset).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Reset" }));
    expect(reset).toHaveBeenCalledWith("payslip", "standard");
    expect(await screen.findByRole("status")).toHaveTextContent("is back to its original settings");
  });

  it("Download sample saves the preview PDF", async () => {
    const user = userEvent.setup();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    renderPage();
    await user.click(await screen.findByRole("button", { name: "Edit Regular payslip – Simple" }));
    await user.click(screen.getByRole("button", { name: "Download sample" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(payroll.previewDocumentTemplate).toHaveBeenCalledWith("payslip", "simple", {});
  });

  it("a signature that is not a PNG or JPEG is refused before it is sent", async () => {
    const user = userEvent.setup({ applyAccept: false });
    renderPage();
    await openKind(user, "Salary revision letter");
    await user.click(screen.getByRole("button", { name: "Edit Salary revision letter – Standard" }));
    await user.upload(screen.getByLabelText("Signature image"), new File(["x"], "sign.gif", { type: "image/gif" }));
    expect(screen.getByRole("alert")).toHaveTextContent("The signature must be a PNG or JPEG image.");
  });

  it("someone who may only view sees the layouts and previews but no Edit or Set as default", async () => {
    signIn("hr_admin", "view");
    renderPage();
    await screen.findByRole("list", { name: "Regular payslip layouts" });
    expect(screen.queryByRole("button", { name: /^Edit / })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Set .* as default/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: /^Preview / }).length).toBe(3);
  });

  it("a switched-off letter shows Enable now, and the button switches it on", async () => {
    const user = userEvent.setup();
    const list = kinds();
    list[1].enabled = false;
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(list);
    const switched = { ...kinds()[1], enabled: true };
    const enable = vi.spyOn(payroll, "setDocumentEnabled").mockResolvedValue(switched);
    renderPage();
    const menu = await screen.findByRole("navigation", { name: "Template types" });
    expect(within(menu).getByRole("button", { name: /Salary revision letter/ })).toHaveTextContent("Off");
    await openKind(user, "Salary revision letter");
    expect(screen.getByRole("note")).toHaveTextContent("Salary revision letter is switched off");
    await user.click(screen.getByRole("button", { name: "Enable now" }));
    expect(enable).toHaveBeenCalledWith("revision_letter", true);
    expect(await screen.findByRole("status")).toHaveTextContent("Salary revision letter is switched on.");
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("a switched-on letter can be switched off", async () => {
    const user = userEvent.setup();
    const list = kinds();
    list[1].enabled = true;
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(list);
    const disable = vi.spyOn(payroll, "setDocumentEnabled").mockResolvedValue({ ...kinds()[1], enabled: false });
    renderPage();
    await openKind(user, "Salary revision letter");
    await user.click(screen.getByRole("button", { name: "Switch off" }));
    expect(disable).toHaveBeenCalledWith("revision_letter", false);
    expect(await screen.findByRole("note")).toHaveTextContent("is switched off");
  });

  it("someone who may only view sees a switched-off letter but no Enable now", async () => {
    signIn("hr_admin", "view");
    const user = userEvent.setup();
    const list = kinds();
    list[1].enabled = false;
    vi.spyOn(payroll, "listDocumentTemplates").mockResolvedValue(list);
    renderPage();
    await openKind(user, "Salary revision letter");
    expect(screen.getByRole("note")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enable now" })).toBeNull();
  });
});
