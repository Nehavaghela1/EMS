import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, AxiosHeaders } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PayrunSubStepRecords } from "../components/PayrunSubStepRecords";
import * as stepsApi from "../api/payrunSteps";
import * as hrApi from "../../hr/api";
import { ToastProvider } from "../../../app/toast-context";
import type { Employee, Page } from "../../hr/api";

/* Package 25, finding 3: HR gives back loss of pay from an earlier month on the pay run's
   LOP reversal step. Only the network is mocked; the amount shown is the server's. */

function renderIt(readOnly = false, rows: stepsApi.StepRecordRow[] = []) {
  const onChanged = vi.fn().mockResolvedValue(undefined);
  render(
    <ToastProvider>
      <PayrunSubStepRecords
        slug="lop_reversal"
        stepKey="leaves_attendance"
        rows={rows}
        period={{ year: 2026, month: 12 }}
        readOnly={readOnly}
        onChanged={onChanged}
      />
    </ToastProvider>,
  );
  return onChanged;
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(hrApi, "listEmployees").mockResolvedValue({
    items: [{ id: "e1", first_name: "Asha", last_name: "Rao", employee_code: "E001" }],
    total: 1,
    page: 1,
    limit: 8,
  } as unknown as Page<Employee>);
});

describe("LOP reversal on the pay run", () => {
  it("sends the person, earlier month, days and reason, never an amount", async () => {
    const create = vi.spyOn(stepsApi, "createLopReversal").mockResolvedValue({});
    const onChanged = renderIt();
    const user = userEvent.setup();
    const give = screen.getByRole("button", { name: "Give back" });
    expect(give).toBeDisabled();
    await user.type(screen.getByRole("combobox", { name: "Employee" }), "As");
    await user.click(await screen.findByText(/Asha Rao/));
    await user.type(screen.getByLabelText("Month the LOP was taken"), "2026-10");
    await user.type(screen.getByLabelText("Days to give back"), "1.5");
    await user.type(screen.getByLabelText("Reason"), "Leave approved late");
    await user.click(give);
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({
        employee_id: "e1",
        source_period_year: 2026,
        source_period_month: 10,
        reversed_days: "1.5",
        comment: "Leave approved late",
        period_year: 2026,
        period_month: 12,
      }),
    );
    expect(onChanged).toHaveBeenCalled();
  });

  it("shows the server's amount for each reversal", () => {
    renderIt(true, [
      {
        id: "r1",
        employee_id: "e1",
        employee_name: "Asha Rao",
        employee_code: "E001",
        source_period: "2026-10",
        reversed_days: "1.00",
        amount: "1516.13",
        comment: "Leave approved late",
      },
    ]);
    expect(screen.getByText("1516.13")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Give back" })).not.toBeInTheDocument();
  });

  it("a refusal from the server is shown to HR", async () => {
    const refusal = new AxiosError("422", "ERR_BAD_REQUEST", undefined, undefined, {
      status: 422,
      statusText: "Unprocessable",
      headers: {},
      config: { headers: new AxiosHeaders() },
      data: {
        error: {
          code: "validation_error",
          message: "Only 1.00 loss-of-pay days of 2026-10 are left to give back.",
          details: null,
          request_id: "r",
        },
      },
    });
    vi.spyOn(stepsApi, "createLopReversal").mockRejectedValue(refusal);
    renderIt();
    const user = userEvent.setup();
    await user.type(screen.getByRole("combobox", { name: "Employee" }), "As");
    await user.click(await screen.findByText(/Asha Rao/));
    await user.type(screen.getByLabelText("Month the LOP was taken"), "2026-10");
    await user.type(screen.getByLabelText("Days to give back"), "3");
    await user.type(screen.getByLabelText("Reason"), "x");
    await user.click(screen.getByRole("button", { name: "Give back" }));
    expect(await screen.findByText(/left to give back/)).toBeInTheDocument();
  });
});
