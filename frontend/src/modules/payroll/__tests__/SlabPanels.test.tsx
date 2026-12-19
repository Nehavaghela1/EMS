import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { PtSlabPanel, TaxSlabPanel } from "../components/SlabPanels";
import * as payroll from "../api";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 5 fix 11: the filter and its results share one panel; no state, year or
 * country is written into the screen. Only the network is mocked. */

function signIn(country: string) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u",
      email: "hr@acme.test",
      role: "hr_admin",
      company_id: "c",
      grants: {},
      locale: { country, currency: "INR", date_format: "DD/MM/YYYY", timezone: "Asia/Kolkata", number_locale: "en-IN" },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function pt(id: string, state: string, amount: string): payroll.PtSlab {
  return {
    id,
    country: "IN",
    state,
    income_min: "10000.00",
    income_max: null,
    monthly_amount: amount,
    source_note: `${state} PT notification`,
  } as unknown as payroll.PtSlab;
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("professional tax slabs", () => {
  it("narrows the rows to the chosen state, in the same panel", async () => {
    signIn("IN");
    vi.spyOn(payroll, "listPtSlabs").mockResolvedValue([pt("a", "Maharashtra", "200.00"), pt("b", "Karnataka", "150.00")]);
    render(<PtSlabPanel />);

    const panel = screen.getByRole("region", { name: "Professional tax slabs" });
    expect(await within(panel).findByRole("cell", { name: "Maharashtra" })).toBeInTheDocument();
    expect(within(panel).getByRole("cell", { name: "Karnataka" })).toBeInTheDocument();

    await userEvent.selectOptions(within(panel).getByLabelText("State"), "Karnataka");

    expect(within(panel).queryByRole("cell", { name: "Maharashtra" })).not.toBeInTheDocument();
    expect(within(panel).getByRole("cell", { name: "Karnataka" })).toBeInTheDocument();
  });
});

describe("income tax slabs", () => {
  it("asks for the company's own country and refetches when a filter changes", async () => {
    signIn("AE");
    const list = vi.spyOn(payroll, "listTaxSlabs").mockResolvedValue([]);
    render(<TaxSlabPanel />);

    const y = new Date().getFullYear();
    await vi.waitFor(() => expect(list).toHaveBeenCalledWith("AE", `${y}-${y + 1}`, undefined));

    const panel = screen.getByRole("region", { name: "Income tax slabs" });
    await userEvent.selectOptions(within(panel).getByLabelText("Regime"), "old");

    await vi.waitFor(() => expect(list).toHaveBeenLastCalledWith("AE", `${y}-${y + 1}`, "old"));
    expect(await within(panel).findByText(`No income tax slabs recorded for ${y}-${y + 1}.`)).toBeInTheDocument();
  });
});
