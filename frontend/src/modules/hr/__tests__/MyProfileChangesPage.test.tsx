import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MyProfileChangesPage } from "../pages/MyProfileChangesPage";
import * as hrApi from "../api";
import * as identityApi from "../../identity/api";
import type { ProfileChange } from "../api";
import type { CompanySetting } from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import * as savedViews from "../../../shared/api/savedViews";

type Grants = NonNullable<AuthContextModule.CurrentUser["grants"]>;

/** An employee who may ask for (and cancel) their own profile changes. */
const EMPLOYEE_GRANTS = {
  "hr.profile_changes": { level: "operate", scope: "own", mode: "default" },
  "company.profile": { level: "view", scope: "own", mode: "default" },
} satisfies Grants;

function signInEmployee() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "asha@acme.test",
      role: "employee",
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants: EMPLOYEE_GRANTS,
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function needing(fields: string[]): CompanySetting[] {
  return [
    {
      key: "hr.profile_fields_needing_approval",
      section: "profile_changes",
      label: "Profile fields that need approval",
      description: "",
      type: "choices",
      choices: ["first_name", "last_name", "personal_email", "phone", "gender"],
      minimum: null,
      maximum: null,
      value: fields,
      default: [],
      is_overridden: fields.length > 0,
      editable: false,
    },
  ];
}

const WAITING: ProfileChange = {
  id: "pc1",
  employee_id: "e1",
  fields: ["phone"],
  changes: { phone: "9876500001" },
  reason: null,
  status: "pending",
  created_at: "2026-12-10T00:00:00Z",
  decided_at: null,
};

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/profile/changes"]}>
        <MyProfileChangesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Package 4.3: MyProfileChangesPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
    signInEmployee();
  });

  it("says so when nothing needs approval", async () => {
    vi.spyOn(identityApi, "getCompanySettings").mockResolvedValue(needing([]));
    vi.spyOn(hrApi, "listMyProfileChanges").mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText(/nothing on your profile needs approval/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /send for approval/i })).toBeNull();
  });

  it("sends only the fields that were filled in", async () => {
    vi.spyOn(identityApi, "getCompanySettings").mockResolvedValue(needing(["phone", "first_name"]));
    vi.spyOn(hrApi, "listMyProfileChanges").mockResolvedValue([]);
    const send = vi.spyOn(hrApi, "requestProfileChange").mockResolvedValue(WAITING);
    const user = userEvent.setup();
    renderPage();

    await user.type(await screen.findByLabelText("New phone"), "9876500001");
    await user.type(screen.getByLabelText("Reason (optional)"), "New SIM");
    await user.click(screen.getByRole("button", { name: "Send for approval" }));
    expect(send).toHaveBeenCalledWith({ phone: "9876500001" }, "New SIM");
    expect(await screen.findByRole("status")).toHaveTextContent("Change request sent for approval.");
  });

  it("a waiting request blocks a new one and can be cancelled", async () => {
    vi.spyOn(identityApi, "getCompanySettings").mockResolvedValue(needing(["phone"]));
    vi.spyOn(hrApi, "listMyProfileChanges").mockResolvedValue([WAITING]);
    const cancel = vi.spyOn(hrApi, "cancelProfileChange").mockResolvedValue({ ...WAITING, status: "cancelled" });
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText("Waiting for approval")).toBeInTheDocument();
    expect(screen.getByLabelText("New phone")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send for approval" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(cancel).toHaveBeenCalledWith("pc1");
  });
});
