import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { AxiosError, AxiosHeaders } from "axios";
import * as payrollApi from "../api";
import { StatutoryIdsCard } from "../components/StatutoryIdsCard";

vi.mock("../api");

const IDS: payrollApi.EmployeeStatutoryIds = {
  employee_id: "e1",
  fields: [
    { key: "uan", label: "UAN", hint: "Invalid UAN. Must be 12 digits.", value: "100200300400" },
    { key: "pf_member_id", label: "PF member ID", hint: "", value: null },
    { key: "esi_ip_number", label: "ESI IP number", hint: "", value: "3100123456" },
  ],
};

function conflict(message: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("refused", "ERR_BAD_REQUEST", undefined, undefined, {
    status: 409,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "conflict", message, details: null, request_id: "r1" } },
  });
}

describe("WP44: an employee's statutory numbers", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(payrollApi.getEmployeeStatutoryIds).mockResolvedValue(IDS);
  });

  it("shows each number the country has, and which are missing", async () => {
    render(<StatutoryIdsCard employeeId="e1" canEdit={false} />);
    const card = await screen.findByRole("region", { name: "Statutory numbers" });
    expect(within(card).getByText("100200300400")).toBeInTheDocument();
    expect(within(card).getByText("Not recorded")).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("HR changes only what changed; an emptied box clears the number", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.updateEmployeeStatutoryIds).mockResolvedValue({
      ...IDS,
      fields: IDS.fields.map((f) =>
        f.key === "pf_member_id" ? { ...f, value: "MHBAN00123450000001234" } : f.key === "esi_ip_number" ? { ...f, value: null } : f,
      ),
    });
    render(<StatutoryIdsCard employeeId="e1" canEdit />);
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await user.type(screen.getByLabelText("PF member ID"), "mhban 0012345 0000001234");
    await user.clear(screen.getByLabelText("ESI IP number"));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(payrollApi.updateEmployeeStatutoryIds).toHaveBeenCalledWith("e1", {
      pf_member_id: "MHBAN00123450000001234",
      esi_ip_number: null,
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Statutory numbers saved.");
    expect(screen.getByText("MHBAN00123450000001234")).toBeInTheDocument();
  });

  it("the server's refusal stays on screen with the form open", async () => {
    const user = userEvent.setup();
    vi.mocked(payrollApi.updateEmployeeStatutoryIds).mockRejectedValue(conflict("Another employee already has this UAN."));
    render(<StatutoryIdsCard employeeId="e1" canEdit />);
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const uan = screen.getByLabelText("UAN");
    await user.clear(uan);
    await user.type(uan, "100200300401");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another employee already has this UAN.");
    expect(screen.getByLabelText("UAN")).toHaveValue("100200300401");
  });

  it("a country with no statutory numbers shows nothing", async () => {
    vi.mocked(payrollApi.getEmployeeStatutoryIds).mockResolvedValue({ employee_id: "e1", fields: [] });
    const { container } = render(<StatutoryIdsCard employeeId="e1" canEdit />);
    await vi.waitFor(() => expect(payrollApi.getEmployeeStatutoryIds).toHaveBeenCalled());
    await vi.waitFor(() => expect(container.querySelector("section")).toBeNull());
  });
});
