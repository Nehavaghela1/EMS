import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { PoliciesPage } from "../pages/PoliciesPage";
import { LeaveTypesPage } from "../pages/LeaveTypesPage";
import * as tl from "../../time_leave/api";
import * as hr from "../../hr/api";
import * as identity from "../../identity/api";
import * as AuthContextModule from "../../../app/auth-context";
import type { CompanySetting, CompanyLocation } from "../../identity/api";
import type { LeaveType } from "../../time_leave/api";

const LEAVE_TYPE: LeaveType = {
  id: "lt1",
  name: "Casual",
  code: "CL",
  annual_allowance: "12.0",
  carry_forward_limit: "2.0",
  max_consecutive_days: null,
  requires_approval: true,
  is_paid: true,
  is_encashable: false,
  is_active: true,
  accrual: "yearly",
  year_end_action: "carry_forward_cap",
  carry_expiry_months: null,
  negative_balance_limit: "0.0",
  sandwich_rule: false,
  group_id: null,
};

function renderPage(page: "policies" | "leave-types" = "policies") {
  return render(
    <MemoryRouter>
      {page === "policies" ? <PoliciesPage /> : <LeaveTypesPage />}
    </MemoryRouter>,
  );
}

describe("Package 7.4: Policies screen", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // The owner: every grant (UI-01 gates each control on its permission).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u1", email: "o@acme.test", role: "owner", company_id: "c1", is_active: true, must_change_password: false, employee: null, permissions: [] } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    vi.spyOn(hr, "listGroups").mockResolvedValue([
      { id: "g1", name: "Factory", description: null, match: "any", is_system: false, member_count: 3 },
    ]);
    vi.spyOn(tl, "listLeaveTypes").mockResolvedValue([LEAVE_TYPE]);
    vi.spyOn(tl, "listAttendancePolicies").mockResolvedValue([]);
    vi.spyOn(hr, "listEmployees").mockResolvedValue({
      items: [{ id: "e9", first_name: "Asha", last_name: "Rao", employee_code: "A-9" } as hr.Employee],
      total: 1,
      page: 1,
      limit: 100,
    } as unknown as Awaited<ReturnType<typeof hr.listEmployees>>);
    vi.spyOn(hr, "listDepartments").mockResolvedValue({
      items: [
        { id: "d1", name: "Finance" } as hr.Department,
        { id: "d2", name: "Operations" } as hr.Department,
      ],
      total: 2,
      page: 1,
      limit: 100,
    } as unknown as Awaited<ReturnType<typeof hr.listDepartments>>);
    vi.spyOn(hr, "listPeopleList").mockImplementation(async (kind) =>
      kind === "grades"
        ? [{ id: "gr1", name: "Senior", is_active: true } as hr.PeopleListItem]
        : [{ id: "ds1", name: "Engineer", is_active: true } as hr.PeopleListItem],
    );
    vi.spyOn(tl, "listWorkCalendars").mockResolvedValue([]);
    vi.spyOn(identity, "listLocations").mockResolvedValue([
      { id: "loc1", name: "Pune plant" } as CompanyLocation,
    ]);
    vi.spyOn(identity, "getCompanySettings").mockResolvedValue([
      { key: "leave.year_start_month", value: 4 } as unknown as CompanySetting,
    ]);
  });

  it("attendance: a policy for a group, taken from leave first, and settling a month", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(tl, "createAttendancePolicy").mockResolvedValue({ id: "p1", ...({} as tl.AttendancePolicyInput) });
    const settle = vi.spyOn(tl, "settleAttendanceMonth").mockResolvedValue({
      month: 11,
      year: 2026,
      employees: 4,
      penalties: [
        { employee_id: "e1", policy_id: "p1", kind: "late", marks: 3, dates: [], days: "0.5", leave_type_id: "lt1", leave_days: "0.5", lop_days: "0" },
        { employee_id: "e2", policy_id: "p1", kind: "missed_punch", marks: 1, dates: [], days: "1", leave_type_id: null, leave_days: "0", lop_days: "1" },
      ],
    });
    renderPage();
    await user.type(await screen.findByLabelText("Name"), " Factory rules ");
    await user.selectOptions(screen.getByLabelText("Applies to"), "group");
    await user.selectOptions(screen.getByLabelText("Group"), "g1");
    await user.clear(screen.getByLabelText("Late marks per penalty"));
    await user.type(screen.getByLabelText("Late marks per penalty"), "3");
    await user.selectOptions(screen.getByLabelText("Late penalty (days)"), "0.5");
    await user.selectOptions(screen.getByLabelText("Take penalties from"), "lt1");
    await user.click(screen.getByRole("button", { name: "Save policy" }));
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({
        name: "Factory rules",
        group_id: "g1",
        late_marks_per_penalty: 3,
        late_penalty_days: "0.5",
        deduct_leave_type_id: "lt1",
      }),
    );
    await user.clear(screen.getByLabelText("Month"));
    await user.type(screen.getByLabelText("Month"), "11");
    await user.clear(screen.getByLabelText("Year"));
    await user.type(screen.getByLabelText("Year"), "2026");
    await user.click(screen.getByRole("button", { name: "Settle month" }));
    expect(settle).toHaveBeenCalledWith(2026, 11);
    expect(await screen.findByText(/2 penalties for 4 employees in 11\/2026: 0.5 leave days, 1 loss-of-pay days/)).toBeInTheDocument();
  });

  it("7.1b: Applies to offers people, departments, roles and levels, each with its own list", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(tl, "createAttendancePolicy").mockResolvedValue({ id: "p2", ...({} as tl.AttendancePolicyInput) });
    renderPage();
    await user.type(await screen.findByLabelText("Name"), "Finance rules");
    const appliesTo = screen.getByLabelText("Applies to");
    expect(within(appliesTo).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Everyone",
      "A person",
      "A department",
      "A job role (designation)",
      "A level (grade)",
      "A location",
      "A system role",
      "A group",
    ]);
    await user.selectOptions(appliesTo, "department");
    const save = screen.getByRole("button", { name: "Save policy" });
    expect(save).toBeDisabled(); // a department must be chosen first
    const dept = screen.getByLabelText("Department");
    expect(within(dept).getByRole("option", { name: "Operations" })).toBeInTheDocument();
    await user.selectOptions(dept, "d1");
    await user.clear(screen.getByLabelText(/^Priority/));
    await user.type(screen.getByLabelText(/^Priority/), "20");
    await user.click(save);
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Finance rules", department_id: "d1", group_id: null, grade_id: null, priority: 20 }),
    );

    await user.selectOptions(screen.getByLabelText("Applies to"), "grade");
    expect(within(screen.getByLabelText("Level")).getByRole("option", { name: "Senior" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Applies to"), "employee");
    expect(within(screen.getByLabelText("Person")).getByRole("option", { name: "Asha Rao (A-9)" })).toBeInTheDocument();
    expect(screen.queryByLabelText(/^Priority/)).not.toBeInTheDocument(); // a person's policy always wins
    await user.selectOptions(screen.getByLabelText("Applies to"), "user_role");
    expect(within(screen.getByLabelText("System role")).getByRole("option", { name: "Manager" })).toBeInTheDocument();
  });

  it("7.1b: the list says what each policy applies to, and Edit reopens it on its target", async () => {
    const user = userEvent.setup();
    vi.spyOn(tl, "listAttendancePolicies").mockResolvedValue([
      {
        id: "p3",
        name: "Ops",
        group_id: null,
        employee_id: null,
        department_id: "d2",
        designation_id: null,
        grade_id: null,
        location_id: null,
        user_role: null,
        priority: 30,
        late_grace_minutes: 10,
        late_marks_per_penalty: 3,
        late_penalty_days: "0.5",
        short_marks_per_penalty: 0,
        short_penalty_days: "0",
        missed_punch_penalty_days: "0",
        deduct_leave_type_id: null,
      },
    ]);
    renderPage();
    expect(await screen.findByText("Department: Operations")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Edit Ops" }));
    expect(screen.getByLabelText("Applies to")).toHaveValue("department");
    expect(screen.getByLabelText("Department")).toHaveValue("d2");
  });

  it("7.1b: with no groups yet, choosing a group says where to make one", async () => {
    const user = userEvent.setup();
    vi.spyOn(hr, "listGroups").mockResolvedValue([]);
    renderPage();
    await user.selectOptions(await screen.findByLabelText("Applies to"), "group");
    expect(screen.getByText(/No groups yet. Create one in Settings → Workplace → Groups/)).toBeInTheDocument();
  });

  it("calendar: weekly offs, which Saturdays, and half days are sent as chosen", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(tl, "createWorkCalendar").mockResolvedValue({ id: "c1", name: "Plant", location_id: "loc1", weekend_days: [7], saturday_off_weeks: [2, 4], half_day_weekdays: [] });
    renderPage();
    await user.click(screen.getByRole("tab", { name: "Calendar" }));
    await user.type(await screen.findByLabelText("Name"), "Plant");
    await user.selectOptions(screen.getByLabelText("Location"), "loc1");
    const weekly = screen.getByRole("group", { name: "Weekly off" });
    await user.click(within(weekly).getByLabelText("Sat"));
    const saturdays = screen.getByRole("group", { name: "Saturdays of the month off" });
    await user.click(within(saturdays).getByLabelText("2nd"));
    await user.click(within(saturdays).getByLabelText("4th"));
    await user.click(screen.getByRole("button", { name: "Save calendar" }));
    expect(create).toHaveBeenCalledWith({
      name: "Plant",
      location_id: "loc1",
      weekend_days: [7],
      saturday_off_weeks: [2, 4],
      half_day_weekdays: [],
    });
  });

  it("leave: a type's policy is saved, and the leave year changes only after a preview", async () => {
    const user = userEvent.setup();
    const update = vi.spyOn(tl, "updateLeaveType").mockResolvedValue(LEAVE_TYPE);
    vi.spyOn(tl, "previewLeaveYearChange").mockResolvedValue({
      current_start_month: 4,
      start_month: 1,
      current_year: 2026,
      effect: "closes_now",
      current_year_ends: "2027-02-09",
      next_year_starts: "2027-02-10",
      possible_from: null,
      closing: [
        { employee_id: "e1", employee_name: "Asha Rao", leave_type: "Casual", unused: "5.0", action: "carry_forward_cap", carried: "2.0", encashed: "0", lapsed: "3.0" },
      ],
    });
    const change = vi.spyOn(tl, "changeLeaveYear").mockResolvedValue({} as tl.LeaveYearPreview);
    // Work prompt 23: the leave tab is now its own screen, Settings → Leave → Leave types.
    renderPage("leave-types");
    await user.selectOptions(await screen.findByLabelText("Leave type"), "lt1");
    await user.selectOptions(screen.getByLabelText("Builds up"), "monthly");
    await user.selectOptions(screen.getByLabelText("At year end"), "encash");
    await user.click(screen.getByLabelText(/sandwich rule/i));
    await user.click(screen.getByRole("button", { name: "Save leave policy" }));
    expect(update).toHaveBeenCalledWith("lt1", expect.objectContaining({ accrual: "monthly", year_end_action: "encash", sandwich_rule: true }));

    expect(screen.queryByRole("button", { name: /change the leave year/i })).toBeNull();
    await user.selectOptions(screen.getByLabelText("New start month"), "1");
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Asha Rao")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change the leave year to January" }));
    expect(change).toHaveBeenCalledWith(1);
  });

  it("Package 25 (finding 7): HR edits the days a year, paid and encashable; only changes travel", async () => {
    const user = userEvent.setup();
    const update = vi.spyOn(tl, "updateLeaveType").mockResolvedValue(LEAVE_TYPE);
    renderPage("leave-types");
    await user.selectOptions(await screen.findByLabelText("Leave type"), "lt1");
    const days = screen.getByLabelText("Days a year");
    await user.clear(days);
    await user.type(days, "15");
    await user.click(screen.getByLabelText(/Unused days are paid in the full and final/));
    await user.click(screen.getByRole("button", { name: "Save leave policy" }));
    // The paid flag did not change, so it is not sent (the server locks it once used).
    expect(update).toHaveBeenCalledWith("lt1", { annual_allowance: "15", is_encashable: true });
  });

  it("Package 25 (finding 7): a company adds its own leave type", async () => {
    const user = userEvent.setup();
    const create = vi.spyOn(tl, "createLeaveType").mockResolvedValue({ ...LEAVE_TYPE, id: "lt2", name: "Study", code: "STU" });
    renderPage("leave-types");
    const add = await screen.findByRole("button", { name: "Add leave type" });
    expect(add).toBeDisabled();
    await user.type(screen.getByLabelText("Name"), " Study ");
    await user.type(screen.getByLabelText("Code"), "STU");
    const days = screen.getByLabelText("Days a year for the new type");
    await user.clear(days);
    await user.type(days, "5");
    await user.click(screen.getByLabelText("Paid"));
    await user.click(add);
    expect(create).toHaveBeenCalledWith({
      name: "Study",
      code: "STU",
      annual_allowance: "5",
      is_paid: false,
      is_encashable: false,
    });
    expect(await screen.findByText('Leave type "Study" added.')).toBeInTheDocument();
  });

  it("work prompt 23: Policies no longer has a Leave tab; Leave types has its own screen", async () => {
    renderPage();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Attendance", "Calendar"]);
  });

  it("leave: a refused change offers no button", async () => {
    const user = userEvent.setup();
    vi.spyOn(tl, "previewLeaveYearChange").mockResolvedValue({
      current_start_month: 1,
      start_month: 4,
      current_year: 2027,
      effect: "refused",
      current_year_ends: null,
      next_year_starts: null,
      possible_from: "2027-04-01",
      closing: [],
    });
    // Work prompt 23: the leave tab is now its own screen, Settings → Leave → Leave types.
    renderPage("leave-types");
    await user.selectOptions(await screen.findByLabelText("New start month"), "4");
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText(/on or after 2027-04-01/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /change the leave year/i })).toBeNull();
  });
});
