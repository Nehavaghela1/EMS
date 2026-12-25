import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MyLettersPage } from "../pages/MyLettersPage";
import { LetterRequestsPage } from "../pages/LetterRequestsPage";
import * as hrApi from "../api";
import type { Letter, LetterTypeInfo } from "../api";
import * as AuthContextModule from "../../../app/auth-context";
import * as savedViews from "../../../shared/api/savedViews";

type Grants = NonNullable<AuthContextModule.CurrentUser["grants"]>;

/** The signed-in person with exactly the grants the scenario needs. */
function signIn(role: "employee" | "hr_admin", grants: Grants) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "someone@acme.test",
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

const EMPLOYEE_GRANTS = { "hr.letters": { level: "operate", scope: "own", mode: "default" } } satisfies Grants;
const HR_GRANTS = {
  "hr.letters": { level: "view", scope: "company", mode: "default" },
  "hr.letters_issue": { level: "operate", scope: "company", mode: "default" },
  "hr.employees": { level: "view", scope: "company", mode: "default" },
} satisfies Grants;

const TYPES: LetterTypeInfo[] = [
  { key: "experience", label: "Experience certificate", needs_purpose: false, for_former_employees: true },
  { key: "relieving", label: "Relieving letter", needs_purpose: false, for_former_employees: true },
  { key: "bonafide", label: "Bonafide certificate", needs_purpose: true, for_former_employees: false },
  { key: "address_proof", label: "Address proof letter", needs_purpose: true, for_former_employees: false },
];

function letter(over: Partial<Letter>): Letter {
  return {
    id: "l1",
    employee_id: "e1",
    employee_name: "Asha Rao",
    employee_code: "ACME-0001",
    letter_type: "bonafide",
    purpose: "a visa",
    status: "pending",
    created_at: "2026-12-10T00:00:00Z",
    decided_at: null,
    rejection_reason: null,
    subject: null,
    body: null,
    ...over,
  };
}

describe("Package 6.4: letters", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
    vi.spyOn(hrApi, "listLetterTypes").mockResolvedValue(TYPES);
  });

  it("an employee can only ask for current-employee letters, with a purpose", async () => {
    signIn("employee", EMPLOYEE_GRANTS);
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listMyLetters").mockResolvedValue([]);
    const send = vi.spyOn(hrApi, "requestLetter").mockResolvedValue(letter({}));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <MyLettersPage />
      </MemoryRouter>
      </QueryClientProvider>,
    );
    const select = await screen.findByLabelText("Letter");
    await waitFor(() => expect(screen.getByRole("option", { name: "Bonafide certificate" })).toBeInTheDocument());
    expect(screen.queryByRole("option", { name: "Relieving letter" })).toBeNull();
    await user.selectOptions(select, "bonafide");
    const ask = screen.getByRole("button", { name: "Ask HR" });
    expect(ask).toBeDisabled();
    await user.type(screen.getByLabelText(/what is it for/i), "  a visa ");
    await user.click(ask);
    expect(send).toHaveBeenCalledWith("bonafide", "a visa");
    expect(await screen.findByRole("status")).toHaveTextContent(/letter requested/i);
  });

  it("an issued letter can be downloaded and a pending one cancelled", async () => {
    signIn("employee", EMPLOYEE_GRANTS);
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listMyLetters").mockResolvedValue([
      letter({ id: "a", status: "issued" }),
      letter({ id: "b", letter_type: "address_proof", status: "pending" }),
    ]);
    const download = vi.spyOn(hrApi, "downloadLetter").mockResolvedValue();
    const cancel = vi.spyOn(hrApi, "cancelLetter").mockResolvedValue(letter({ status: "cancelled" }));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <MyLettersPage />
      </MemoryRouter>
      </QueryClientProvider>,
    );
    await user.click(await screen.findByRole("button", { name: "Download Bonafide certificate" }));
    expect(download).toHaveBeenCalledWith("a");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(cancel).toHaveBeenCalledWith("b");
  });

  it("HR issues and rejects with a reason", async () => {
    signIn("hr_admin", HR_GRANTS);
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listLetterRequests").mockResolvedValue([letter({ id: "x" }), letter({ id: "y", employee_name: "Ravi" })]);
    const issue = vi.spyOn(hrApi, "issueLetter").mockResolvedValue(letter({ status: "issued" }));
    const reject = vi.spyOn(hrApi, "rejectLetter").mockResolvedValue(letter({ status: "rejected" }));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <LetterRequestsPage />
      </MemoryRouter>
      </QueryClientProvider>,
    );
    const issues = await screen.findAllByRole("button", { name: "Issue" });
    await user.click(issues[0]);
    expect(issue).toHaveBeenCalledWith("x");
    await user.click(screen.getAllByRole("button", { name: "Reject" })[1]);
    const confirm = screen.getByRole("button", { name: "Confirm reject" });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText("Reason"), " Use the portal ");
    await user.click(confirm);
    expect(reject).toHaveBeenCalledWith("y", "Use the portal");
  });

  it("HR issues a relieving letter directly for a former employee", async () => {
    signIn("hr_admin", HR_GRANTS);
    const user = userEvent.setup();
    vi.spyOn(hrApi, "listLetterRequests").mockResolvedValue([]);
    const find = vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
      items: [{ id: "e9", first_name: "Old", last_name: "Hand", employee_code: "ACME-0009" } as hrApi.Employee],
      total: 1,
      page: 1,
      limit: 10,
      pages: 1,
    } as unknown as Awaited<ReturnType<typeof hrApi.listEmployees>>);
    const direct = vi.spyOn(hrApi, "issueLetterDirectly").mockResolvedValue(letter({ status: "issued" }));
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <LetterRequestsPage />
      </MemoryRouter>
      </QueryClientProvider>,
    );
    await user.type(await screen.findByLabelText("Employee"), "Old");
    await user.click(screen.getByLabelText(/only former employees/i));
    await user.click(screen.getByRole("button", { name: "Find" }));
    expect(find).toHaveBeenCalledWith(expect.objectContaining({ q: "Old", is_active: false }));
    await user.selectOptions(await screen.findByLabelText("Choose employee"), "e9");
    await user.selectOptions(screen.getByLabelText("Letter"), "relieving");
    await user.click(screen.getByRole("button", { name: "Issue letter" }));
    expect(direct).toHaveBeenCalledWith("e9", "relieving", null);
  });
});
