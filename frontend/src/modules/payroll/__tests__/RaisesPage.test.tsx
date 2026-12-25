import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AxiosError, type AxiosResponse } from "axios";
import { RaisesPage } from "../pages/RaisesPage";
import * as payroll from "../api";
import * as hr from "../../hr/api";
import * as savedViews from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
// Screens write money from the company locale (work prompt 34): these tests sign in as an Indian company.
import { INDIA_LOCALE } from "../../../test-utils/locale";

/** Package 9.2: the Raises screen. */

const RAISE: payroll.RaiseProposal = {
  id: "r1",
  employee_id: "e1",
  employee_name: "Asha Rao",
  employee_code: "E1",
  summary_id: null,
  increment_percent: "10.00",
  current_ctc: "600000.00",
  proposed_ctc: "660000.00",
  effective_from: "2027-01-01",
  reason: "Annual",
  status: "pending",
  proposed_by: "u-hr",
  created_at: "2026-12-11T00:00:00Z",
  decided_at: null,
  salary_id: null,
};

function as(role: AuthContextModule.UserRole, id = "u-hr") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: { id, email: "x@x.test", role, grants: defaultGrants(role), company_id: "c", is_active: true, must_change_password: false, employee: null, permissions: [], locale: INDIA_LOCALE },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function renderPage(path = "/payroll/raises") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <RaisesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("9.2 Raises page", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(savedViews, "listSavedViews").mockResolvedValue([]);
    vi.spyOn(hr, "listEmployees").mockResolvedValue({
      items: [{ id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "E1" }],
      total: 1,
      page: 1,
      limit: 100,
      pages: 1,
    } as never);
  });

  it("HR proposes in percent and sees the amounts", async () => {
    const user = userEvent.setup();
    as("hr_admin");
    vi.spyOn(payroll, "listRaises").mockResolvedValue([RAISE]);
    const propose = vi.spyOn(payroll, "proposeRaise").mockResolvedValue(RAISE);
    renderPage();
    const row = within(within(await screen.findByRole("region", { name: "Raises" })).getByRole("table")).getAllByRole("row")[1];
    expect(within(row).getByText("₹6,00,000.00")).toBeInTheDocument();
    expect(within(row).getByText("₹6,60,000.00")).toBeInTheDocument();
    expect(within(row).getByText("Waiting for approval")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Employee"), "e1");
    await user.type(screen.getByLabelText("Percent"), " 7.50 ");
    await user.type(screen.getByLabelText("Starts on"), "2027-01-01");
    await user.type(screen.getByLabelText("Reason"), "Promotion");
    await user.click(screen.getByRole("button", { name: "Propose" }));
    expect(propose).toHaveBeenCalledWith({
      employee_id: "e1",
      effective_from: "2027-01-01",
      reason: "Promotion",
      increment_percent: "7.50",
    });
    expect(await screen.findByRole("status")).toHaveTextContent("waiting for approval");
  });

  it("HR can propose a new CTC instead", async () => {
    const user = userEvent.setup();
    as("hr_admin");
    vi.spyOn(payroll, "listRaises").mockResolvedValue([]);
    const propose = vi.spyOn(payroll, "proposeRaise").mockResolvedValue(RAISE);
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Employee"), "e1");
    await user.selectOptions(screen.getByLabelText("Raise as"), "ctc");
    await user.type(screen.getByLabelText("New CTC (₹)"), "650000.00");
    await user.type(screen.getByLabelText("Starts on"), "2027-01-01");
    await user.type(screen.getByLabelText("Reason"), "Market");
    await user.click(screen.getByRole("button", { name: "Propose" }));
    expect(propose).toHaveBeenCalledWith(expect.objectContaining({ proposed_ctc: "650000.00" }));
    expect(propose.mock.calls[0][0]).not.toHaveProperty("increment_percent");
  });

  it("a manager proposes in percent only and sees no amount columns", async () => {
    as("manager", "u-mgr");
    vi.spyOn(payroll, "listRaises").mockResolvedValue([{ ...RAISE, current_ctc: null, proposed_ctc: null, proposed_by: "u-mgr" }]);
    renderPage();
    const table = within(await screen.findByRole("region", { name: "Raises" })).getByRole("table");
    expect(within(table).queryByText("Current CTC")).not.toBeInTheDocument();
    expect(within(screen.getByLabelText("Raise as")).queryByRole("option", { name: "New yearly CTC" })).not.toBeInTheDocument();
    expect(within(table).getByRole("button", { name: "Cancel the raise for Asha Rao" })).toBeInTheDocument();
  });

  it("from an appraisal the employee is filled in and the amount may be left empty", async () => {
    const user = userEvent.setup();
    as("hr_admin");
    vi.spyOn(payroll, "listRaises").mockResolvedValue([]);
    const propose = vi.spyOn(payroll, "proposeRaise").mockResolvedValue(RAISE);
    renderPage("/payroll/raises?employee=e1&summary=s9");
    await waitFor(() => expect(screen.getByLabelText("Employee")).toHaveValue("e1"));
    expect(screen.getByLabelText("Reason")).toHaveValue("Annual appraisal");
    await user.type(screen.getByLabelText("Starts on"), "2027-04-01");
    await user.click(screen.getByRole("button", { name: "Propose" }));
    expect(propose).toHaveBeenCalledWith({
      employee_id: "e1",
      effective_from: "2027-04-01",
      reason: "Annual appraisal",
      summary_id: "s9",
    });
  });

  it("shows the server's refusal and cancels a pending raise", async () => {
    const user = userEvent.setup();
    as("hr_admin");
    vi.spyOn(payroll, "listRaises").mockResolvedValue([RAISE]);
    vi.spyOn(payroll, "proposeRaise").mockRejectedValue(
      new AxiosError("x", "ERR", undefined, undefined, {
        status: 409,
        data: { error: { code: "conflict", message: "This employee already has a raise waiting for approval.", details: null, request_id: "r" } },
      } as AxiosResponse),
    );
    const cancel = vi.spyOn(payroll, "cancelRaise").mockResolvedValue({ ...RAISE, status: "cancelled" });
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Employee"), "e1");
    await user.type(screen.getByLabelText("Percent"), "5");
    await user.type(screen.getByLabelText("Starts on"), "2027-01-01");
    await user.type(screen.getByLabelText("Reason"), "x");
    await user.click(screen.getByRole("button", { name: "Propose" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already has a raise waiting");
    await user.click(screen.getByRole("button", { name: "Cancel the raise for Asha Rao" }));
    expect(cancel).toHaveBeenCalledWith("r1");
  });
});
