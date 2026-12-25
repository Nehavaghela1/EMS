import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { ToastProvider } from "../../../app/toast-context";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { ManagePayslips } from "../components/ManagePayslips";
import * as api from "../api/runPayslips";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";

/** Package 9 Part C screen. Only the network layer is mocked. */

const ROWS: api.RunPayslipRow[] = [
  {
    employee_id: "e1",
    payroll_item_id: "i1",
    employee_code: "E001",
    name: "Asha Rao",
    department: "Engineering",
    location: "Pune",
    year: 2026,
    month: 11,
    active: true,
    released: true,
    held: false,
    email_sent: false,
  },
  {
    employee_id: "e2",
    payroll_item_id: "i2",
    employee_code: "E002",
    name: "Vikram Shah",
    department: null,
    location: null,
    year: 2026,
    month: 11,
    active: false,
    released: false,
    held: true,
    email_sent: true,
  },
];

function renderIt(canOperate = true) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <ManagePayslips runId="r1" periodLabel="NOV 2026" canOperate={canOperate} />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id: "u-hr", email: "hr@acme.test", role: "hr_admin", company_id: "c", grants: defaultGrants("hr_admin") } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(api, "listRunPayslips").mockResolvedValue(ROWS);
  vi.spyOn(api, "listPayslipChannels").mockResolvedValue([{ key: "email", label: "Send Payslips by email" }]);
  vi.spyOn(hrApi, "listDepartments").mockResolvedValue({
    items: [{ id: "d1", name: "Engineering" }],
    total: 1,
    page: 1,
    pages: 1,
    limit: 100,
  } as unknown as Awaited<ReturnType<typeof hrApi.listDepartments>>);
  vi.spyOn(identityApi, "listLocations").mockResolvedValue([]);
});

describe("Manage payslips (P53)", () => {
  it("lists Released and Email Sent as the server reports them, with the relieved banner", async () => {
    renderIt();
    const asha = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    const cells = within(asha).getAllByText(/^(Yes|No)$/).map((c) => c.textContent);
    expect(cells).toEqual(["Yes", "No"]);
    const vikram = screen.getByText("Vikram Shah").closest("tr") as HTMLElement;
    expect(within(vikram).getAllByText(/^(Yes|No)$/).map((c) => c.textContent)).toEqual(["No", "Yes"]);
    expect(within(vikram).getByText("(relieved)")).toBeInTheDocument();
    expect(screen.getByText(/Employees who are relieved will not receive/)).toBeInTheDocument();
  });

  it("releases only the ticked rows and reloads", async () => {
    const user = userEvent.setup();
    const rel = vi.spyOn(api, "releasePayslips").mockResolvedValue({ updated: 1 });
    renderIt();
    await user.click(await screen.findByRole("checkbox", { name: "Select Vikram Shah" }));
    await user.click(screen.getByRole("button", { name: "Release Payslips" }));
    expect(rel).toHaveBeenCalledWith("r1", ["e2"]);
    expect(await screen.findByText("1 payslips released.")).toBeInTheDocument();
    expect(api.listRunPayslips).toHaveBeenCalledTimes(2);
  });

  it("offers a send button only for configured channels, and sends through it", async () => {
    const user = userEvent.setup();
    const send = vi.spyOn(api, "deliverPayslips").mockResolvedValue({
      channel: "email",
      sent: 1,
      skipped: [{ employee_id: "e2", reason: "Relieved employees do not receive payslips" }],
    });
    renderIt();
    await screen.findByText("Asha Rao");
    // The shared bulk bar appears once rows are ticked; the header box ticks every shown row.
    await user.click(screen.getByRole("checkbox", { name: "Select all shown rows" }));
    expect(await screen.findByRole("button", { name: "Send Payslips by email" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /WhatsApp|SMS/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send Payslips by email" }));
    expect(send).toHaveBeenCalledWith("r1", "email", ["e1", "e2"]);
    expect(await screen.findByText(/1 payslips sent. 1 not sent: Relieved employees/)).toBeInTheDocument();
  });

  it("search filters on the server; a viewer gets no bulk actions or checkboxes", async () => {
    const user = userEvent.setup();
    renderIt(false);
    await screen.findByText("Asha Rao");
    await user.type(screen.getByRole("textbox", { name: "Search payslips" }), "E001");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(api.listRunPayslips).toHaveBeenLastCalledWith("r1", { search: "E001" });
    expect(screen.queryByRole("button", { name: "Release Payslips" })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });
});
