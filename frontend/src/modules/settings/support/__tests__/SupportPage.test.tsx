import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { SupportPage } from "../SupportPage";
import { PlatformSupportPage } from "../../../platform/pages/PlatformSupportPage";
import * as supportApi from "../../../platform/supportApi";
import * as identityApi from "../../../identity/api";
import * as savedViewsApi from "../../../../shared/api/savedViews";
import * as AuthContextModule from "../../../../app/auth-context";
import { defaultGrants } from "../../../../test-utils/defaultGrants";
import type { PlatformTicketDetail, SupportConfig, SupportTicketDetail } from "../../../platform/supportApi";

/** Package 19 Part A: the company's Support screen and the super admin's. */

function signIn(role: AuthContextModule.UserRole) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      grants: role === "super_admin" ? {} : defaultGrants(role),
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

function renderPage(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const TICKET: SupportTicketDetail = {
  id: "t1",
  number: 1,
  reference: "T-00001",
  subject: "Payslip will not open",
  category: "problem",
  category_label: "Something is not working",
  status: "in_progress",
  raised_by: "Asha Rao",
  created_at: "2026-12-20T10:00:00Z",
  updated_at: "2026-12-21T10:00:00Z",
  description: "Nothing happens.",
  attachments: [{ id: "f1", file_name: "screen.png", file_size: 10 }],
  messages: [{ id: "m1", side: "support", author: null, body: "We are on it.", created_at: "2026-12-21T10:00:00Z" }],
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViewsApi, "listSavedViews").mockResolvedValue([]);
  vi.spyOn(supportApi, "listSupportCategories").mockResolvedValue([
    { key: "problem", label: "Something is not working" },
    { key: "other", label: "Something else" },
  ]);
});

describe("Support (company admin, S46, S47, S51)", () => {
  it("shows only the form and the ticket list: no email address and no phone number anywhere", async () => {
    signIn("hr_admin");
    vi.spyOn(supportApi, "listSupportTickets").mockResolvedValue([TICKET]);
    const { container } = renderPage(<SupportPage />);
    expect(await screen.findByText("T-00001")).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Raise a ticket" })).toBeInTheDocument();
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/[\w.+-]+@[\w-]+\.[\w.]+/);
    expect(text).not.toMatch(/\+?\d[\d\s-]{7,}\d/);
    expect(container.querySelector('a[href^="mailto:"], a[href^="tel:"]')).toBeNull();
  });

  it("raises a ticket with its subject, category, description and files", async () => {
    signIn("hr_admin");
    vi.spyOn(supportApi, "listSupportTickets").mockResolvedValue([]);
    vi.spyOn(supportApi, "getSupportTicket").mockResolvedValue(TICKET);
    const raise = vi.spyOn(supportApi, "raiseSupportTicket").mockResolvedValue(TICKET);
    const user = userEvent.setup();
    renderPage(<SupportPage />);
    expect(await screen.findByText("No tickets yet")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Subject/), "  Payslip will not open ");
    await user.selectOptions(await screen.findByLabelText(/Category/), "problem");
    await user.type(screen.getByLabelText(/What happened/), "Nothing happens.");
    const file = new File(["x"], "screen.png", { type: "image/png" });
    await user.upload(screen.getByLabelText(/Attachments/), file);
    await user.click(screen.getByRole("button", { name: "Raise ticket" }));
    expect(raise).toHaveBeenCalledWith({ subject: "Payslip will not open", category: "problem", description: "Nothing happens.", files: [file] });
    // The new ticket opens with its thread.
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("We are on it.")).toBeInTheDocument();
    expect(within(dialog).getByText(/screen\.png/)).toBeInTheDocument();
  });

  it("says what is missing instead of sending an empty ticket", async () => {
    signIn("hr_admin");
    vi.spyOn(supportApi, "listSupportTickets").mockResolvedValue([]);
    const raise = vi.spyOn(supportApi, "raiseSupportTicket");
    const user = userEvent.setup();
    renderPage(<SupportPage />);
    await user.click(await screen.findByRole("button", { name: "Raise ticket" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Fill in the subject, the category and what happened.");
    expect(raise).not.toHaveBeenCalled();
  });

  it("replies in the thread", async () => {
    signIn("hr_admin");
    vi.spyOn(supportApi, "listSupportTickets").mockResolvedValue([TICKET]);
    vi.spyOn(supportApi, "getSupportTicket").mockResolvedValue(TICKET);
    const reply = vi.spyOn(supportApi, "replyToSupportTicket").mockResolvedValue({
      ...TICKET,
      messages: [...TICKET.messages, { id: "m2", side: "company", author: "Asha Rao", body: "Thanks", created_at: "2026-12-22T10:00:00Z" }],
    });
    const user = userEvent.setup();
    renderPage(<SupportPage />);
    await user.click(await screen.findByText("Payslip will not open"));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Reply"), "Thanks");
    await user.click(within(dialog).getByRole("button", { name: "Send reply" }));
    expect(reply).toHaveBeenCalledWith("t1", "Thanks");
    expect(await within(dialog).findByText("Thanks")).toBeInTheDocument();
  });

  it("shows a designed error with a retry when tickets cannot load", async () => {
    signIn("hr_admin");
    const list = vi.spyOn(supportApi, "listSupportTickets").mockRejectedValueOnce(new Error("down")).mockResolvedValue([]);
    const user = userEvent.setup();
    renderPage(<SupportPage />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Tickets could not be loaded.");
    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("No tickets yet")).toBeInTheDocument();
    expect(list).toHaveBeenCalledTimes(2);
  });
});

const CONFIG: SupportConfig = {
  platform: { company_id: null, company_name: null, email: "desk@product.test", phone: "+91 80 4000 1111", subject_template: null, body_template: null, updated_at: null },
  overrides: [],
  placeholders: [
    { name: "company", description: "The company's name" },
    { name: "ticket_id", description: "The ticket's number" },
  ],
  default_subject: "[{{ company }}] Support ticket {{ ticket_id }}: {{ subject }}",
  default_body: "{{ body }}",
};

const FAILED: PlatformTicketDetail = {
  id: "t9",
  company_id: "c2",
  company_name: "Globex",
  number: 3,
  reference: "T-00003",
  subject: "Import stuck",
  category: "data",
  status: "open",
  raised_by: "Ravi",
  delivery_status: "failed",
  delivery_attempts: 2,
  delivery_error: "The send failed (TransientEmailError). It is retried.",
  last_attempt_at: "2026-12-24T10:00:00Z",
  delivered_at: null,
  created_at: "2026-12-24T09:00:00Z",
  description: "The import has been at 0% for an hour.",
  attachments: [],
  messages: [],
};

describe("Platform support (super admin, S48–S50)", () => {
  beforeEach(() => {
    signIn("super_admin");
    vi.spyOn(supportApi, "getSupportConfig").mockResolvedValue(CONFIG);
    vi.spyOn(supportApi, "previewSupportTemplate").mockResolvedValue({ subject: "[Acme Pvt Ltd] Support ticket T-00042: Payslip does not open", body: "When I click" });
    vi.spyOn(identityApi, "listCompanies").mockResolvedValue({ items: [], page: 1, limit: 100, total: 0, pages: 0 } as unknown as Awaited<ReturnType<typeof identityApi.listCompanies>>);
  });

  it("saves the destination and template once for every company, with a live preview", async () => {
    vi.spyOn(supportApi, "listPlatformTickets").mockResolvedValue([]);
    const save = vi.spyOn(supportApi, "setSupportConfig").mockResolvedValue(CONFIG);
    const user = userEvent.setup();
    renderPage(<PlatformSupportPage />);
    const email = await screen.findByLabelText("Support email", { selector: "#pf-email" });
    expect(email).toHaveValue("desk@product.test");
    await user.clear(email);
    await user.type(email, "help@product.test");
    await user.type(screen.getByLabelText("Message subject", { selector: "#pf-subject" }), "New ticket");
    expect(await screen.findByRole("region", { name: "Message preview" })).toHaveTextContent("Payslip does not open");
    await user.click(screen.getByRole("button", { name: "Save for every company" }));
    expect(save).toHaveBeenCalledWith({ email: "help@product.test", phone: "+91 80 4000 1111", subject_template: "New ticket", body_template: "" });
  });

  it("lists a ticket whose send failed and sends it again on request", async () => {
    vi.spyOn(supportApi, "listPlatformTickets").mockResolvedValue([FAILED]);
    vi.spyOn(supportApi, "getPlatformTicket").mockResolvedValue(FAILED);
    const retry = vi.spyOn(supportApi, "retryPlatformTicket").mockResolvedValue({ ...FAILED, delivery_status: "sent", delivery_error: null });
    const user = userEvent.setup();
    renderPage(<PlatformSupportPage />);
    expect(await screen.findByText(/Send failed · 2 tries/)).toBeInTheDocument();
    await user.click(screen.getByText("Import stuck"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/TransientEmailError/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Send now" }));
    expect(retry).toHaveBeenCalledWith("t9");
    expect(await within(dialog).findByText("Sent")).toBeInTheDocument();
  });
});
