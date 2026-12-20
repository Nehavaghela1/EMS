import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MyPayPanel } from "../components/MyPayPanel";
import * as api from "../api/myPay";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 9 Part F screen. Only the network layer is mocked; every figure comes from it. */

const EXPLAINED: api.MyPayExplained = {
  payroll_item_id: "i2",
  year: 2026,
  month: 11,
  gross: "48000.00",
  total_deductions: "3000.00",
  net: "45000.00",
  lop_days: "2",
  previous_year: 2026,
  previous_month: 10,
  previous_net: "47667.00",
  previous_lop_days: "0",
  net_change: "-2667.00",
  lines: [
    { name: "Basic", kind: "earning", previous_amount: "26667.00", current_amount: "24000.00", change: "-2667.00" },
  ],
  reasons: ["Loss-of-pay days went from 0 to 2.", "Basic went down."],
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      role: "employee",
      company_id: "c",
      locale: { currency: "INR", number_locale: "en-IN" },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
  vi.spyOn(api, "fetchUnreleasedMonths").mockResolvedValue([{ year: 2026, month: 12 }]);
  vi.spyOn(api, "fetchMyRecoveries").mockResolvedValue([]);
  vi.spyOn(api, "fetchMyPayExplained").mockResolvedValue(EXPLAINED);
});

describe("My pay (Part F)", () => {
  it("names a month that is not yet released instead of leaving it missing", async () => {
    render(<MyPayPanel payslipId={null} />);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Your payslip for December 2026 is not yet released.",
    );
    expect(api.fetchMyPayExplained).not.toHaveBeenCalled();
  });

  it("explains the selected payslip with the server's reasons and figures", async () => {
    render(<MyPayPanel payslipId="i2" />);
    expect(await screen.findByText("My pay, explained — November 2026")).toBeInTheDocument();
    expect(api.fetchMyPayExplained).toHaveBeenCalledWith("i2");
    const why = screen.getByRole("list", { name: "Why it changed" });
    expect(within(why).getByText("Loss-of-pay days went from 0 to 2.")).toBeInTheDocument();
    expect(screen.getAllByText(/2,667/).length).toBeGreaterThan(0);
    expect(screen.getByRole("columnheader", { name: "October 2026" })).toBeInTheDocument();
  });

  it("shows the salary structure only when asked, and loans only when there are any", async () => {
    const user = userEvent.setup();
    const get = vi.spyOn(api, "fetchMySalaryStructure").mockResolvedValue({
      structure_name: "Standard",
      annual_ctc: "600000.00",
      effective_from: "2026-04-01",
      lines: [
        { code: "BASIC", name: "Basic", type: "earning", annual_amount: "300000.00", monthly_amount: "25000.00", note: "Part of your pay each month." },
      ],
    });
    render(<MyPayPanel payslipId={null} />);
    await screen.findByRole("status");
    expect(screen.queryByText("My loans and advances")).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Show my salary structure" }));
    expect(await screen.findByText("Part of your pay each month.")).toBeInTheDocument();
    expect(screen.getByText(/6,00,000/)).toBeInTheDocument();
  });

  it("marks an instalment the net-pay floor reduced", async () => {
    vi.spyOn(api, "fetchMyRecoveries").mockResolvedValue([
      {
        kind: "loan",
        total_amount: "6000.00",
        instalment_amount: "2000.00",
        recovered_to_date: "1500.00",
        outstanding: "4500.00",
        floor_adjusted: true,
        instalments: [{ year: 2026, month: 11, amount: "1500.00", reduced_by_net_pay_floor: true }],
      },
    ]);
    render(<MyPayPanel payslipId={null} />);
    expect(await screen.findByText("My loans and advances")).toBeInTheDocument();
    expect(screen.getByText(/4,500/)).toBeInTheDocument();
    expect(screen.getByText(/Less was taken so your take-home pay stayed above the minimum/)).toBeInTheDocument();
  });
});
