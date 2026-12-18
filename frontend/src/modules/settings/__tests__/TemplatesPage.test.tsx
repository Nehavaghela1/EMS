import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AxiosError, AxiosHeaders } from "axios";
import { TemplatesPage } from "../pages/TemplatesPage";
import * as platformApi from "../../platform/api";
import type { MessageTemplate } from "../../platform/api";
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

const TPL: MessageTemplate = {
  key: "leave.decision",
  label: "Leave decision email",
  description: "Sent when leave is decided.",
  kind: "email",
  fields: [
    { name: "employee.first_name", description: "First name", sample: "Asha" },
    { name: "leave.decision", description: "approved or rejected", sample: "approved" },
  ],
  subject: "Your leave request was {{ leave.decision }}",
  body: "Hi",
  default_subject: "Your leave request was {{ leave.decision }}",
  default_body: "Hi",
  is_custom: false,
};

function renderPage(path = "/settings/templates") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <TemplatesPage />
    </MemoryRouter>,
  );
}

describe("Package 5.3: TemplatesPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    signIn();
  });

  it("lists templates and opens one from the link", async () => {
    vi.spyOn(platformApi, "listTemplates").mockResolvedValue([TPL]);
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText("Default")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Leave decision email" }));
    expect(screen.getByLabelText("Subject")).toHaveValue(TPL.subject);
  });

  it("inserts a field, saves, and previews", async () => {
    vi.spyOn(platformApi, "listTemplates").mockResolvedValue([TPL]);
    const save = vi.spyOn(platformApi, "saveTemplate").mockResolvedValue({ ...TPL, body: "Hi {{ employee.first_name }}", is_custom: true });
    vi.spyOn(platformApi, "previewTemplate").mockResolvedValue({ subject: "Your leave request was approved", text: "Hi Asha", html: "" });
    const user = userEvent.setup();
    renderPage("/settings/templates?key=leave.decision");

    const body = await screen.findByLabelText("Body");
    await user.click(body);
    await user.keyboard("{End} ");
    await user.click(screen.getByRole("button", { name: "{{ employee.first_name }}" }));
    expect(body).toHaveValue("Hi {{ employee.first_name }}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(save).toHaveBeenCalledWith("leave.decision", TPL.subject, "Hi {{ employee.first_name }}");
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Hi Asha")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Use default wording" })).toBeInTheDocument();
  });

  it("shows the server's refusal for an unknown field", async () => {
    vi.spyOn(platformApi, "listTemplates").mockResolvedValue([TPL]);
    const refusal = new AxiosError("Unprocessable", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 422,
      statusText: "Unprocessable",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: { error: { code: "validation_error", message: "These merge fields do not exist for this template: employee.salary.", details: null, request_id: "r" } },
    });
    vi.spyOn(platformApi, "saveTemplate").mockRejectedValue(refusal);
    const user = userEvent.setup();
    renderPage("/settings/templates?key=leave.decision");
    await user.type(await screen.findByLabelText("Body"), " {{ employee.salary }}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("employee.salary");
  });
});
