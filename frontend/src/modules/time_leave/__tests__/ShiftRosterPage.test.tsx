import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError } from "axios";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ShiftRosterPage } from "../pages/ShiftRosterPage";
import * as timeLeaveApi from "../api";
import * as hrApi from "../../hr/api";
import * as AuthContextModule from "../../../app/auth-context";

vi.mock("../api");
vi.mock("../../hr/api");

const shifts = [
  { id: "s-morning", name: "Morning", start_time: "06:00:00", end_time: "14:00:00", break_minutes: 30, night_allowance: "0.00", shift_allowance: "100.00", is_active: true, created_at: "2026-01-01T00:00:00Z" },
  { id: "s-night", name: "Night", start_time: "22:00:00", end_time: "06:00:00", break_minutes: 30, night_allowance: "200.00", shift_allowance: "0.00", is_active: true, created_at: "2026-01-01T00:00:00Z" },
] as timeLeaveApi.Shift[];

const page = <T,>(items: T[]) => ({ items, total: items.length, page: 1, limit: 100, pages: 1, has_next: false });

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <ShiftRosterPage />
    </QueryClientProvider>,
  );
}

describe("ShiftRosterPage (WP37)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    // These scenarios are about the full-power user (the owner passes every grant).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u-owner",
        email: "owner@acme.test",
        role: "owner",
        company_id: "c1",
        is_active: true,
        must_change_password: false,
        employee: null,
        permissions: [],
        grants: {},
      } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.mocked(timeLeaveApi.listShifts).mockResolvedValue(page(shifts) as never);
    vi.mocked(timeLeaveApi.listRotations).mockResolvedValue([
      { id: "rot-1", name: "Four on four off", pattern: ["s-night", "s-night", null], is_active: true, created_at: "2026-01-01T00:00:00Z" },
    ]);
    vi.mocked(timeLeaveApi.listRotationAssignments).mockResolvedValue([
      { id: "as-1", rotation_id: "rot-1", employee_id: null, department_id: "d-1", group_id: null, anchor_date: "2026-12-07", effective_to: null },
    ]);
    vi.mocked(timeLeaveApi.getRoster).mockResolvedValue({
      rows: [
        {
          employee_id: "e-1",
          employee_name: "Asha Rao",
          employee_code: "E001",
          days: [
            { date: "2026-12-14", shift_id: "s-night", shift_name: "Night", source: "rotation", day_off: false },
            { date: "2026-12-15", shift_id: null, shift_name: null, source: "rotation", day_off: true },
          ],
        },
      ],
    });
    vi.mocked(timeLeaveApi.saveRotation).mockResolvedValue({ id: "rot-2", name: "x", pattern: [], is_active: true, created_at: "" });
    vi.mocked(timeLeaveApi.setShiftOverride).mockResolvedValue();
    vi.mocked(hrApi.listEmployees).mockResolvedValue(page([{ id: "e-1", first_name: "Asha", last_name: "Rao" }]) as never);
    vi.mocked(hrApi.listDepartments).mockResolvedValue(page([{ id: "d-1", name: "Operations" }]) as never);
    vi.mocked(hrApi.listGroups).mockResolvedValue([]);
  });

  it("explains the three steps, and says what is missing when there is nothing to choose", async () => {
    const user = userEvent.setup();
    vi.mocked(timeLeaveApi.listRotations).mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText("1. Make a rotation")).toBeInTheDocument();
    expect(screen.getByText("2. Give it to people")).toBeInTheDocument();
    expect(screen.getByText("3. Check the roster")).toBeInTheDocument();
    expect(await screen.findByText("No rotations yet: create one in step 1 above first.")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("For"), "group");
    expect(screen.getByText(/No groups yet. Create one in Settings → Workplace → Groups/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Assign rotation" })).toBeDisabled();
  });

  it("shows each rotation's pattern by shift name and who it is assigned to", async () => {
    renderPage();
    expect(await screen.findByText("Night · Night · Off")).toBeInTheDocument();
    expect(await screen.findByText(/Department: Operations/)).toBeInTheDocument();
  });

  it("builds a 5-on-2-off rotation from the quick start and sends that pattern", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("Night · Night · Off");
    await user.type(screen.getByLabelText("Rotation name"), "Mornings");
    await user.click(screen.getByRole("button", { name: "5 on, 2 off" }));
    await user.selectOptions(screen.getByLabelText("Day 2"), "s-night");
    await user.click(screen.getByRole("button", { name: "Create rotation" }));
    await waitFor(() =>
      expect(timeLeaveApi.saveRotation).toHaveBeenCalledWith(
        { name: "Mornings", pattern: ["s-morning", "s-night", "s-morning", "s-morning", "s-morning", null, null] },
        undefined,
      ),
    );
  });

  it("changes one person's day from the roster grid", async () => {
    const user = userEvent.setup();
    renderPage();
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    expect(within(row).getByRole("button", { name: "Off" })).toBeInTheDocument();
    await user.click(within(row).getByRole("button", { name: "Night" }));
    await user.selectOptions(screen.getByLabelText("Shift for Asha Rao on 2026-12-14"), "__off__");
    await waitFor(() =>
      expect(timeLeaveApi.setShiftOverride).toHaveBeenCalledWith({ employee_id: "e-1", date: "2026-12-14", shift_id: null }),
    );
  });

  it("shows the server's message when a save is refused", async () => {
    const user = userEvent.setup();
    vi.mocked(timeLeaveApi.saveRotation).mockRejectedValue(
      new AxiosError("conflict", "ERR_BAD_REQUEST", undefined, undefined, {
        status: 409,
        data: { error: { code: "CONFLICT", message: "A rotation with this name already exists.", details: null, request_id: "r" } },
      } as never),
    );
    renderPage();
    await screen.findByText("Night · Night · Off");
    await user.type(screen.getByLabelText("Rotation name"), "Four on four off");
    await user.click(screen.getByRole("button", { name: "Add a day" }));
    await user.click(screen.getByRole("button", { name: "Create rotation" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A rotation with this name already exists.");
  });
});
