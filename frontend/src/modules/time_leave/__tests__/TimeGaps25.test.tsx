import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import * as timeLeaveApi from "../api";
import * as hrApi from "../../hr/api";
import * as savedViewsApi from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";
import { ToastProvider } from "../../../app/toast-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";
import { ShiftsPage } from "../pages/ShiftsPage";
import { AttendancePage } from "../pages/AttendancePage";
import { ShiftAssignmentField } from "../components/ShiftAssignmentField";
import { AttendancePenaltiesCard } from "../components/AttendancePenaltiesCard";

vi.mock("../api");
vi.mock("../../hr/api");
vi.mock("../components/TodayAttendanceCard", () => ({ TodayAttendanceCard: () => null }));
vi.mock("../../../shared/api/savedViews", async (importOriginal) => ({
  ...(await importOriginal<typeof savedViewsApi>()),
  listSavedViews: vi.fn(),
}));

// Package 25 phase 3, time and leave (finding 26): the shift form's punch window and own
// weekend, assigning a department on the server, ending an assignment from the profile, HR's
// direct attendance correction and delete, and the penalties list. Only the network is mocked.

function signIn(role: AuthContextModule.UserRole, grants = defaultGrants(role)) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: {
        id: "emp-me",
        employee_code: "E0",
        first_name: "Me",
        last_name: null,
        department_id: null,
        position: null,
      },
      permissions: [],
      grants,
    } as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

function wrap(ui: ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <ToastProvider>
        <MemoryRouter>{ui}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

const page = <T,>(items: T[]) => ({ items, total: items.length, page: 1, limit: 100, pages: 1, has_next: false });

const SHIFT: timeLeaveApi.Shift = {
  id: "s1",
  name: "Day",
  start_time: "09:00:00",
  end_time: "18:00:00",
  break_minutes: 60,
  night_allowance: "0.00",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(savedViewsApi.listSavedViews).mockResolvedValue([]);
});

describe("Shift form and department assignment", () => {
  beforeEach(() => {
    signIn("hr_admin");
    vi.mocked(timeLeaveApi.listShifts).mockResolvedValue(page([SHIFT]));
    vi.mocked(hrApi.listEmployees).mockResolvedValue(page([]) as never);
    vi.mocked(hrApi.listDepartments).mockResolvedValue(
      page([{ id: "d1", name: "Sales", employee_count: 4 }]) as never,
    );
  });

  it("sends the punch window, auto check-out and the shift's own weekend", async () => {
    vi.mocked(timeLeaveApi.createShift).mockResolvedValue(SHIFT);
    const user = userEvent.setup();
    wrap(<ShiftsPage />);
    await user.click(await screen.findByText("+ New shift"));
    const form = screen.getByRole("button", { name: "Create shift" }).closest("form") as HTMLElement;
    await user.type(within(form).getAllByRole("textbox")[0], "Late");
    await user.type(screen.getByLabelText("Early punch allowed (minutes)"), "30");
    await user.type(screen.getByLabelText("Late punch-out allowed (minutes)"), "45");
    await user.type(screen.getByLabelText("Auto check-out after shift end (minutes)"), "120");
    await user.click(screen.getByLabelText("This shift has its own weekend"));
    const days = screen.getByRole("group", { name: "Weekend days" });
    await user.click(within(days).getByLabelText("Sat")); // untick Saturday, keep Sunday
    await user.click(screen.getByRole("button", { name: "Create shift" }));

    await waitFor(() =>
      expect(timeLeaveApi.createShift).toHaveBeenCalledWith(
        expect.objectContaining({
          name: "Late",
          margin_before_minutes: 30,
          margin_after_minutes: 45,
          auto_checkout_after_minutes: 120,
          weekend_days: [7],
        }),
      ),
    );
  });

  it("refuses a weekend of no days", async () => {
    const user = userEvent.setup();
    wrap(<ShiftsPage />);
    await user.click(await screen.findByText("+ New shift"));
    const form = screen.getByRole("button", { name: "Create shift" }).closest("form") as HTMLElement;
    await user.type(within(form).getAllByRole("textbox")[0], "Late");
    await user.click(screen.getByLabelText("This shift has its own weekend"));
    const days = screen.getByRole("group", { name: "Weekend days" });
    await user.click(within(days).getByLabelText("Sat"));
    await user.click(within(days).getByLabelText("Sun"));
    await user.click(screen.getByRole("button", { name: "Create shift" }));
    expect(await screen.findByText(/between one and six weekend days/i)).toBeInTheDocument();
    expect(timeLeaveApi.createShift).not.toHaveBeenCalled();
  });

  it("assigns a department through the server and says who was skipped", async () => {
    vi.mocked(timeLeaveApi.assignShiftToDepartment).mockResolvedValue({
      assigned: ["e1", "e2", "e3"],
      skipped: [{ employee_id: "e4", reason: "already has a shift" }],
    });
    const user = userEvent.setup();
    wrap(<ShiftsPage />);
    await user.click(await screen.findByText("Assign"));
    await user.click(screen.getByRole("button", { name: /By Department/ }));
    await user.selectOptions(screen.getByDisplayValue("— Select Department —"), "d1");
    await user.click(screen.getByRole("button", { name: "Confirm & Assign" }));

    await waitFor(() =>
      expect(timeLeaveApi.assignShiftToDepartment).toHaveBeenCalledWith(
        "s1",
        expect.objectContaining({ department_id: "d1" }),
      ),
    );
    expect(timeLeaveApi.assignShift).not.toHaveBeenCalled();
    expect(await screen.findByText(/assigned to 3 employee\(s\)/)).toHaveTextContent(/1/);
  });
});

describe("Ending a shift assignment from the profile", () => {
  const ASSIGNED: timeLeaveApi.AssignedShiftDetail = {
    assignment_id: "as1",
    shift: SHIFT,
    effective_from: "2026-01-01",
    effective_to: null,
  };

  it("HR ends the assignment on the chosen last day", async () => {
    signIn("hr_admin");
    vi.mocked(timeLeaveApi.updateShiftAssignment).mockResolvedValue({} as never);
    const user = userEvent.setup();
    wrap(<ShiftAssignmentField employeeId="e1" assigned={ASSIGNED} />);
    expect(screen.getByText(/Day \(09:00 - 18:00\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "End assignment" }));
    const last = screen.getByLabelText("Last day on this shift");
    await user.clear(last);
    await user.type(last, "2026-12-31");
    const drawer = screen.getByRole("dialog");
    await user.click(within(drawer).getByRole("button", { name: "End assignment" }));
    await waitFor(() => expect(timeLeaveApi.updateShiftAssignment).toHaveBeenCalledWith("as1", "2026-12-31"));
  });

  it("shows the server's refusal, and offers no end without the grant", async () => {
    signIn("hr_admin");
    vi.mocked(timeLeaveApi.updateShiftAssignment).mockRejectedValue(
      new AxiosError("Conflict", "ERR_BAD_REQUEST", undefined, undefined, {
        status: 409,
        statusText: "Conflict",
        headers: {},
        config: {} as InternalAxiosRequestConfig,
        data: { error: { code: "conflict", message: "Attendance for that day is locked by paid payroll." } },
      } as AxiosResponse),
    );
    const user = userEvent.setup();
    const { unmount } = wrap(<ShiftAssignmentField employeeId="e1" assigned={ASSIGNED} />);
    await user.click(screen.getByRole("button", { name: "End assignment" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "End assignment" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/locked by paid payroll/);
    unmount();

    signIn("manager");
    wrap(<ShiftAssignmentField employeeId="e1" assigned={ASSIGNED} />);
    expect(screen.getByText(/Day \(09:00/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "End assignment" })).toBeNull();
  });

  it("names no shift when none is assigned", () => {
    signIn("hr_admin");
    wrap(<ShiftAssignmentField employeeId="e1" assigned={null} />);
    expect(screen.getByText("Company default shift")).toBeInTheDocument();
  });
});

describe("HR corrects or deletes an attendance day", () => {
  const RECORD: timeLeaveApi.Attendance = {
    id: "at1",
    employee_id: "emp-other",
    employee_name: "Asha Rao",
    employee_code: "E1",
    department_name: "Sales",
    date: "2026-12-01",
    check_in: null,
    check_out: null,
    status: "absent",
    hours_worked: null,
    source: "web",
    notes: null,
    created_at: "2026-12-01T00:00:00Z",
  };

  beforeEach(() => {
    signIn("hr_admin");
    vi.mocked(timeLeaveApi.listAttendance).mockResolvedValue(page([RECORD]) as never);
  });

  async function openMenu(user: ReturnType<typeof userEvent.setup>) {
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "•••" }));
  }

  it("a correction needs a reason and goes straight to the record, not to a request", async () => {
    vi.mocked(timeLeaveApi.regularizeAttendance).mockResolvedValue(RECORD);
    const user = userEvent.setup();
    wrap(<AttendancePage />);
    await openMenu(user);
    await user.click(screen.getByRole("button", { name: /Correct/ }));
    expect(screen.getByText("Correct Attendance — Asha Rao")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Reject/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: /Save correction/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/reason for this correction/i);
    expect(timeLeaveApi.regularizeAttendance).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText("Reason for the correction"), "Badge reader was down");
    await user.click(screen.getByRole("button", { name: /Save correction/ }));
    await waitFor(() =>
      expect(timeLeaveApi.regularizeAttendance).toHaveBeenCalledWith(
        "at1",
        expect.objectContaining({ reason: "Badge reader was down" }),
      ),
    );
    expect(timeLeaveApi.submitRegularizationRequest).not.toHaveBeenCalled();
    expect(await screen.findByText("Attendance corrected.")).toBeInTheDocument();
  });

  it("deletes a record after confirming", async () => {
    vi.mocked(timeLeaveApi.deleteAttendance).mockResolvedValue();
    const user = userEvent.setup();
    wrap(<AttendancePage />);
    await openMenu(user);
    await user.click(screen.getByRole("button", { name: /Delete record/ }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent(/Asha Rao's attendance/);
    expect(timeLeaveApi.deleteAttendance).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(timeLeaveApi.deleteAttendance).toHaveBeenCalledWith("at1"));
  });

  it("a team manager gets no correct or delete action on someone else's day", async () => {
    signIn("manager");
    wrap(<AttendancePage />);
    const row = (await screen.findByText("Asha Rao")).closest("tr") as HTMLElement;
    expect(within(row).queryByRole("button", { name: "•••" })).toBeNull();
  });
});

describe("Attendance penalties", () => {
  it("lists each person's penalties for the month", async () => {
    vi.mocked(timeLeaveApi.listAttendancePenalties).mockResolvedValue([
      {
        employee_id: "e1",
        employee_name: "Asha Rao",
        employee_code: "E1",
        policy_id: "p1",
        kind: "late",
        marks: 3,
        dates: ["2026-11-03", "2026-11-04", "2026-11-05"],
        days: "0.5",
        leave_type_id: null,
        leave_days: "0",
        lop_days: "0.5",
      },
    ]);
    const user = userEvent.setup();
    render(<AttendancePenaltiesCard />);
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Asha Rao")).toBeInTheDocument();
    expect(within(table).getByText("Late arrivals")).toBeInTheDocument();
    expect(within(table).getAllByText("0.5")).toHaveLength(2);

    const month = screen.getByLabelText("Penalty month");
    await user.clear(month);
    await user.type(month, "2026-10");
    await waitFor(() => expect(timeLeaveApi.listAttendancePenalties).toHaveBeenLastCalledWith(2026, 10));
  });

  it("says so when the month has no penalties", async () => {
    vi.mocked(timeLeaveApi.listAttendancePenalties).mockResolvedValue([]);
    render(<AttendancePenaltiesCard />);
    expect(await screen.findByText(/No penalties for this month/)).toBeInTheDocument();
  });
});
