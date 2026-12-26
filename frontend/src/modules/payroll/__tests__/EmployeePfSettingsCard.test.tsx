import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { EmployeePfSettingsCard } from "../components/EmployeePfSettingsCard";
import * as payrollApi from "../api";

/* Package 25, finding 6: HR sets one employee's PF settings on their Salary tab. Only the
   network is mocked. */

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("employee PF settings card", () => {
  it("HR gives the person a capped PF wage and the save sends exactly that", async () => {
    vi.spyOn(payrollApi, "getEmployeePfSettings").mockResolvedValue({
      employee_id: "e1",
      pf_exempt: false,
      pf_wage_rule: null,
    });
    const put = vi.spyOn(payrollApi, "updateEmployeePfSettings").mockResolvedValue({
      employee_id: "e1",
      pf_exempt: false,
      pf_wage_rule: "restricted",
    });
    const user = userEvent.setup();
    render(<EmployeePfSettingsCard employeeId="e1" canEdit />);
    const save = await screen.findByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("PF wage rule"), "restricted");
    await user.click(save);
    await waitFor(() =>
      expect(put).toHaveBeenCalledWith("e1", { pf_exempt: false, pf_wage_rule: "restricted" }),
    );
    expect(await screen.findByText(/next pay run uses them/)).toBeInTheDocument();
  });

  it("excluding the person and going back to the company rule sends null", async () => {
    vi.spyOn(payrollApi, "getEmployeePfSettings").mockResolvedValue({
      employee_id: "e1",
      pf_exempt: false,
      pf_wage_rule: "actual",
    });
    const put = vi.spyOn(payrollApi, "updateEmployeePfSettings").mockResolvedValue({
      employee_id: "e1",
      pf_exempt: true,
      pf_wage_rule: null,
    });
    const user = userEvent.setup();
    render(<EmployeePfSettingsCard employeeId="e1" canEdit />);
    await user.selectOptions(await screen.findByLabelText("PF wage rule"), "");
    await user.click(screen.getByRole("checkbox", { name: "Excluded from provident fund" }));
    expect(screen.getByLabelText("PF wage rule")).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(put).toHaveBeenCalledWith("e1", { pf_exempt: true, pf_wage_rule: null }));
  });

  it("without edit rights the settings show and nothing can be changed", async () => {
    vi.spyOn(payrollApi, "getEmployeePfSettings").mockResolvedValue({
      employee_id: "e1",
      pf_exempt: true,
      pf_wage_rule: null,
    });
    render(<EmployeePfSettingsCard employeeId="e1" canEdit={false} />);
    expect(await screen.findByRole("checkbox", { name: "Excluded from provident fund" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Excluded from provident fund" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  });
});
