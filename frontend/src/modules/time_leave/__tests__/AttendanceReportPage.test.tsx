import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AttendanceReportPage } from "../pages/AttendanceReportPage";
import * as timeLeaveApi from "../api";
import * as hrApi from "../../hr/api";
import * as identityApi from "../../identity/api";
import * as savedViewsApi from "../../../shared/api/savedViews";
import * as AuthContextModule from "../../../app/auth-context";

vi.mock("../api");
vi.mock("../../hr/api");
vi.mock("../../identity/api");
vi.mock("../../../shared/api/savedViews", async (importOriginal) => ({
  ...(await importOriginal<typeof savedViewsApi>()),
  listSavedViews: vi.fn(),
}));

/**
 * Package 22 (O42-O46): the report page shows what the server computed: codes, totals,
 * the present count under each day and the day behind a cell. Only the network is mocked.
 */

const LEGEND: timeLeaveApi.AttendanceReport["legend"] = [
  { state: "present", code: "P", label: "Present" },
  { state: "absent", code: "A", label: "Absent" },
  { state: "half_day", code: "HD", label: "Half day" },
];

function row(over: Partial<timeLeaveApi.ReportRow> = {}): timeLeaveApi.ReportRow {
  return {
    employee_id: "e-1",
    employee_name: "Asha Rao",
    employee_code: "E001",
    department_id: null,
    cells: [
      { date: "2026-11-02", state: "present", code: "P", hours: "7.50", lop: "0", deferred: false },
      { date: "2026-11-03", state: "absent", code: "A", hours: null, lop: "1", deferred: false },
      { date: "2026-11-04", state: "half_day", code: "HD", hours: "4.00", lop: "0.5", deferred: false },
    ],
    totals: { present: "1.5", absent: "1", leave: "0", lop: "1.5", hours: "11.50", overtime_hours: "2.00" },
    run_lop_days: null,
    lop_differs: false,
    ...over,
  };
}

function report(over: Partial<timeLeaveApi.AttendanceReport> = {}): timeLeaveApi.AttendanceReport {
  return {
    year: 2026,
    month: 11,
    start: "2026-11-02",
    end: "2026-11-04",
    legend: LEGEND,
    rows: [row()],
    column_totals: [
      { date: "2026-11-02", present: "1" },
      { date: "2026-11-03", present: "0" },
      { date: "2026-11-04", present: "0.5" },
    ],
    finalized_run: false,
    total: 1,
    page: 1,
    limit: 50,
    pages: 1,
    ...over,
  };
}

function signIn(grants: Record<string, { level: string; scope: string; mode: string }>, role = "hr_admin") {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u-1",
      email: "hr@acme.test",
      role,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
      grants,
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

const HR = {
  "time_leave.attendance": { level: "operate", scope: "company", mode: "role" },
  "time_leave.attendance_export": { level: "operate", scope: "company", mode: "role" },
};
const MANAGER = { "time_leave.attendance": { level: "operate", scope: "team", mode: "role" } };

function renderAt(url = "/attendance/report?month=2026-11") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <AttendanceReportPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function lastCall() {
  const calls = vi.mocked(timeLeaveApi.getAttendanceReport).mock.calls;
  return calls[calls.length - 1];
}

describe("AttendanceReportPage (package 22)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    signIn(HR);
    vi.mocked(timeLeaveApi.getAttendanceReport).mockResolvedValue(report());
    vi.mocked(timeLeaveApi.listShifts).mockResolvedValue({ items: [], total: 0, page: 1, limit: 100, pages: 1, has_next: false });
    vi.mocked(hrApi.listDepartments).mockResolvedValue({ items: [{ id: "d-1", name: "Ops" }], total: 1, page: 1, limit: 100, pages: 1, has_next: false } as never);
    vi.mocked(hrApi.listEmployees).mockResolvedValue({ items: [], total: 0, page: 1, limit: 100, pages: 1, has_next: false } as never);
    vi.mocked(identityApi.listLocations).mockResolvedValue([] as never);
    vi.mocked(savedViewsApi.listSavedViews).mockResolvedValue([]);
  });

  it("O43/O44: shows the server's codes, row totals and present count per day as sent", async () => {
    renderAt();
    const table = await screen.findByRole("table");
    const asha = within(table).getByRole("row", { name: /Asha Rao/ });
    expect(within(asha).getByRole("button", { name: "Asha Rao, 2026-11-03: Absent" })).toHaveTextContent("A");
    expect(within(asha).getByRole("button", { name: "Asha Rao, 2026-11-02: Present" })).toHaveAttribute(
      "title",
      expect.stringContaining("7.50 h"),
    );
    expect(within(asha).getByTestId("total-lop")).toHaveTextContent("1.5");
    expect(within(asha).getByTestId("total-overtime_hours")).toHaveTextContent("2.00");
    expect(screen.getAllByTestId("column-present").map((c) => c.textContent)).toEqual(["1", "0", "0.5"]);
    expect(lastCall()).toEqual([{ year: 2026, month: 11, department_id: undefined, location_id: undefined, shift_id: undefined, employment_type: undefined, manager_id: undefined }, 1, 50]);
  });

  it("O41/O42: the first column stays frozen", async () => {
    renderAt();
    expect((await screen.findByText("Asha Rao")).closest("th")).toHaveClass("grid-frozen");
  });

  it("O42: a filter and the month go to the server, and paging asks for the next page", async () => {
    vi.mocked(timeLeaveApi.getAttendanceReport).mockResolvedValue(report({ total: 120, pages: 3 }));
    const user = userEvent.setup();
    renderAt();
    await screen.findByText("Asha Rao");
    await user.selectOptions(await screen.findByLabelText("Department"), "d-1");
    await waitFor(() => expect(lastCall()[0]).toMatchObject({ year: 2026, month: 11, department_id: "d-1" }));
    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(lastCall()[1]).toBe(2));
    expect(lastCall()[0]).toMatchObject({ department_id: "d-1" });
  });

  it("O45: clicking a cell opens that person's day with its trail", async () => {
    vi.mocked(timeLeaveApi.getAttendanceReportDay).mockResolvedValue({
      employee_id: "e-1",
      employee_name: "Asha Rao",
      date: "2026-11-03",
      state: "absent",
      code: "A",
      hours: null,
      lop: "1",
      paid_leave: "0",
      deferred: false,
      check_in: null,
      check_out: null,
      punches: [],
      corrections: [
        { requested_at: "2026-11-04T05:00:00Z", check_in: null, check_out: null, reason: "Forgot", status: "rejected", decided_by: "Hema", decided_at: "2026-11-05T05:00:00Z" },
      ],
      leaves: [],
      trail: [
        { at: "2026-11-04T05:00:00Z", event: "Correction asked", by: "Asha Rao", note: "Forgot" },
        { at: "2026-11-05T05:00:00Z", event: "Correction rejected", by: "Hema", note: "No proof" },
      ],
    });
    const user = userEvent.setup();
    renderAt();
    await user.click(await screen.findByRole("button", { name: "Asha Rao, 2026-11-03: Absent" }));
    expect(timeLeaveApi.getAttendanceReportDay).toHaveBeenCalledWith("e-1", "2026-11-03");
    const trail = await screen.findByRole("region", { name: "Approval trail" });
    const items = within(trail).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toContain("Correction asked");
    expect(items[1]).toContain("Correction rejected · Hema");
    expect(screen.getByText("No punches.")).toBeInTheDocument();
  });

  it("O47: a row whose approved run paid a different LOP is marked", async () => {
    vi.mocked(timeLeaveApi.getAttendanceReport).mockResolvedValue(
      report({ finalized_run: true, rows: [row({ run_lop_days: "0.5", lop_differs: true })] }),
    );
    renderAt();
    const mark = await screen.findByTitle("The approved run paid 0.5 LOP days; attendance now gives 1.5.");
    expect(mark).toHaveTextContent("⚠");
  });

  it("O46: HR exports the grid and the per-person breakdown; a manager sees no export and no org filters", async () => {
    vi.mocked(timeLeaveApi.exportAttendanceReport).mockResolvedValue();
    const user = userEvent.setup();
    const { unmount } = renderAt();
    await screen.findByText("Asha Rao");
    await user.click(screen.getByRole("button", { name: "Export" }));
    await user.click(screen.getByRole("button", { name: "Export per person" }));
    expect(vi.mocked(timeLeaveApi.exportAttendanceReport).mock.calls.map((c) => c[1])).toEqual(["grid", "breakdown"]);
    unmount();

    signIn(MANAGER, "manager");
    renderAt();
    await screen.findByText("Asha Rao");
    expect(screen.queryByRole("button", { name: "Export" })).toBeNull();
    expect(screen.queryByLabelText("Department")).toBeNull();
  });
});
