import { apiClient } from "../../app/api-client";
import type { Page } from "../../shared/api/pagination";

// --- Attendance (routes 43-49) --------------------------------------------

export type AttendanceStatus =
  | "present"
  | "absent"
  | "half_day"
  | "wfh"
  | "on_leave"
  | "holiday"
  | "weekend"
  | "mispunch"
  | "pending_regularization";

export interface AttendanceRegularization {
  id: string;
  attendance_id: string;
  employee_id: string;
  manager_id?: string | null;
  requested_check_in?: string | null;
  requested_check_out?: string | null;
  reason: string;
  attachment_url?: string | null;
  admin_notes?: string | null;
  status: "pending" | "approved" | "rejected";
  approved_by?: string | null;
  approved_at?: string | null;
  rejection_reason?: string | null;
  created_at: string;
}

export interface AttendancePunch {
  id: string;
  attendance_id: string;
  employee_id: string;
  punched_at: string;
  direction: "in" | "out";
  source: string;
  created_at: string;
}

export interface Attendance {
  id: string;
  employee_id: string;
  employee_name?: string | null;
  employee_code?: string | null;
  department_name?: string | null;
  date: string;
  check_in: string | null;
  check_out: string | null;
  status: AttendanceStatus;
  hours_worked: string | null;
  worked_hours?: string | null;
  span_hours?: string | null;
  outside_hours?: string | null;
  source: string;
  notes: string | null;
  active_regularization?: AttendanceRegularization | null;
  punches?: AttendancePunch[];
  created_at: string;
}

export interface CheckInCoords {
  latitude?: number | null;
  longitude?: number | null;
  device_accuracy?: number | null;
}

export async function checkIn(coords?: CheckInCoords): Promise<Attendance> {
  const { data } = await apiClient.post<Attendance>("/attendance/check-in", coords ?? null);
  return data;
}

export async function checkOut(): Promise<Attendance> {
  const { data } = await apiClient.post<Attendance>("/attendance/check-out");
  return data;
}

export interface CalendarDay {
  date: string;
  day_of_week: number;
  status: string;
  work_duration_hours: string | number | null;
  check_in: string | null;
  check_out: string | null;
  badge_label: string | null;
  holiday_name: string | null;
  leave_type_name: string | null;
  is_today: boolean;
  is_future: boolean;
}

export interface AttendanceCalendarData {
  employee_id: string;
  month: number;
  year: number;
  days: CalendarDay[];
  summary: Record<string, number>;
}

export async function getAttendanceCalendar(params: {
  month: number;
  year: number;
  employee_id?: string;
}): Promise<AttendanceCalendarData> {
  const { data } = await apiClient.get<AttendanceCalendarData>("/attendance/calendar", { params });
  return data;
}

export interface ListAttendanceParams {
  employee_id?: string;
  date_from?: string;
  date_to?: string;
  page: number;
  limit: number;
}

export async function listAttendance(params: ListAttendanceParams): Promise<Page<Attendance>> {
  const { data } = await apiClient.get<Page<Attendance>>("/attendance", { params });
  return data;
}

export interface RegularizeAttendanceInput {
  check_in?: string;
  check_out?: string;
  status?: AttendanceStatus;
  notes?: string;
  reason: string;
}

export async function regularizeAttendance(id: string, input: RegularizeAttendanceInput): Promise<Attendance> {
  const { data } = await apiClient.put<Attendance>(`/attendance/${id}`, input);
  return data;
}

/** HR only (time_leave.attendance operate company); soft delete, audited, refused in a paid month. */
export async function deleteAttendance(id: string): Promise<void> {
  await apiClient.delete(`/attendance/${id}`);
}

export async function submitRegularizationRequest(
  attendanceId: string,
  formData: FormData
): Promise<AttendanceRegularization> {
  const { data } = await apiClient.post<AttendanceRegularization>(
    `/attendance/${attendanceId}/regularize`,
    formData,
    {
      headers: { "Content-Type": "multipart/form-data" },
    }
  );
  return data;
}

export interface ApproveRegularizationInput {
  status: "approved" | "rejected";
  adjusted_check_in?: string;
  adjusted_check_out?: string;
  admin_notes?: string;
  rejection_reason?: string;
}

export async function approveRegularizationRequest(
  regularizationId: string,
  input: ApproveRegularizationInput
): Promise<AttendanceRegularization> {
  const { data } = await apiClient.put<AttendanceRegularization>(
    `/attendance/regularizations/${regularizationId}/approve`,
    input
  );
  return data;
}

export async function getAttendanceRegularization(
  attendanceId: string
): Promise<AttendanceRegularization | null> {
  const { data } = await apiClient.get<AttendanceRegularization | null>(
    `/attendance/${attendanceId}/regularization`
  );
  return data;
}

// --- Shifts (routes 50-54) -------------------------------------------------

export interface Shift {
  id: string;
  name: string;
  start_time: string;
  end_time: string;
  break_minutes: number;
  night_allowance: string | null;
  shift_allowance?: string | null;
  is_active: boolean;
  /** Null means the company's own value applies (package 25 phase 3). ISO weekdays 1-7. */
  weekend_days?: number[] | null;
  margin_before_minutes?: number | null;
  margin_after_minutes?: number | null;
  auto_checkout_after_minutes?: number | null;
  created_at: string;
}

export interface ShiftInput {
  name: string;
  start_time: string;
  end_time: string;
  break_minutes?: number;
  night_allowance?: string;
  shift_allowance?: string;
  weekend_days?: number[] | null;
  margin_before_minutes?: number | null;
  margin_after_minutes?: number | null;
  auto_checkout_after_minutes?: number | null;
}

export async function listShifts(page: number, limit: number): Promise<Page<Shift>> {
  const { data } = await apiClient.get<Page<Shift>>("/shifts", { params: { page, limit } });
  return data;
}

export async function createShift(input: ShiftInput): Promise<Shift> {
  const { data } = await apiClient.post<Shift>("/shifts", input);
  return data;
}

export async function updateShift(id: string, input: Partial<ShiftInput & { is_active: boolean }>): Promise<Shift> {
  const { data } = await apiClient.put<Shift>(`/shifts/${id}`, input);
  return data;
}

export async function deleteShift(id: string): Promise<void> {
  await apiClient.delete(`/shifts/${id}`);
}

export interface AssignShiftInput {
  employee_id: string;
  effective_from: string;
  effective_to?: string;
}

export interface EmployeeShift {
  id: string;
  employee_id: string;
  shift_id: string;
  effective_from: string;
  effective_to: string | null;
}

export async function assignShift(shiftId: string, input: AssignShiftInput): Promise<EmployeeShift> {
  const { data } = await apiClient.post<EmployeeShift>(`/shifts/${shiftId}/assign`, input);
  return data;
}

export interface DepartmentAssignResult {
  assigned: string[];
  skipped: { employee_id: string; reason: string }[];
}

/** The server assigns every active employee of the department; anyone who already has a
 * shift on those dates is skipped and listed, never changed (package 25 phase 3). */
export async function assignShiftToDepartment(
  shiftId: string,
  input: { department_id: string; effective_from: string; effective_to?: string },
): Promise<DepartmentAssignResult> {
  const { data } = await apiClient.post<DepartmentAssignResult>(`/shifts/${shiftId}/assign-department`, input);
  return data;
}

/** End (or move the end of) one person's shift assignment. */
export async function updateShiftAssignment(assignmentId: string, effectiveTo: string | null): Promise<EmployeeShift> {
  const { data } = await apiClient.put<EmployeeShift>(`/shifts/assignments/${assignmentId}`, {
    effective_to: effectiveTo,
  });
  return data;
}

/** HR corrects a day that has already started (what the person really worked). A coming
 * day is changed on the roster instead; the server refuses it here. */
export async function setShiftOverride(input: {
  employee_id: string;
  date: string;
  shift_id: string | null;
  note?: string;
}): Promise<{ id: string }> {
  const { data } = await apiClient.put<{ id: string }>("/shifts/overrides", input);
  return data;
}

/** Clear a past day's correction; the regular rule applies again. */
export async function deleteShiftOverride(overrideId: string): Promise<void> {
  await apiClient.delete(`/shifts/overrides/${overrideId}`);
}

export interface AssignedShiftDetail {
  /** The assignment row, so HR can end it (PUT /shifts/assignments/{id}). */
  assignment_id: string | null;
  shift: Shift;
  effective_from: string;
  effective_to: string | null;
}

export async function getAssignedShift(employeeId: string): Promise<AssignedShiftDetail | null> {
  const { data } = await apiClient.get<AssignedShiftDetail | null>(`/shifts/assigned/${employeeId}`);
  return data;
}


// --- Holidays (routes 55-57) ------------------------------------------------

export interface Holiday {
  id: string;
  name: string;
  date: string;
  is_optional: boolean;
  applies_to_department_id: string | null;
  applies_to_location_id?: string | null;
  description?: string | null;
}

export interface HolidayImportResponse {
  message: string;
  imported_count: number;
  total_holidays: number;
  holidays: Holiday[];
}

export async function listHolidays(year?: number): Promise<Holiday[]> {
  const { data } = await apiClient.get<Holiday[]>("/holidays", {
    params: year ? { year } : undefined,
  });
  return data;
}

export interface HolidayCreateInput {
  name: string;
  date: string;
  is_optional?: boolean;
  applies_to_department_id?: string | null;
  applies_to_location_id?: string | null;
  description?: string | null;
}

export async function createHoliday(input: HolidayCreateInput): Promise<Holiday> {
  const { data } = await apiClient.post<Holiday>("/holidays", input);
  return data;
}

export async function deleteHoliday(id: string): Promise<void> {
  await apiClient.delete(`/holidays/${id}`);
}

// --- WP38: edit, copy a year, optional holidays ---------------------------------

export async function updateHoliday(id: string, input: HolidayCreateInput): Promise<Holiday> {
  const { data } = await apiClient.put<Holiday>(`/holidays/${id}`, input);
  return data;
}

export async function copyHolidayYear(
  fromYear: number,
  toYear: number,
): Promise<{ copied: number; skipped: number }> {
  const { data } = await apiClient.post<{ copied: number; skipped: number }>("/holidays/copy-year", {
    from_year: fromYear,
    to_year: toYear,
  });
  return data;
}

export interface MyOptionalHolidays {
  year: number;
  allowed: number;
  used: number;
  holidays: { holiday: Holiday; taken: boolean; claim_id: string | null }[];
}

export async function getMyOptionalHolidays(year: number): Promise<MyOptionalHolidays> {
  const { data } = await apiClient.get<MyOptionalHolidays>("/holidays/optional", { params: { year } });
  return data;
}

export async function takeOptionalHoliday(holidayId: string, employeeId?: string): Promise<void> {
  await apiClient.post(`/holidays/${holidayId}/take`, employeeId ? { employee_id: employeeId } : {});
}

export async function cancelOptionalHoliday(claimId: string): Promise<void> {
  await apiClient.delete(`/holidays/optional/claims/${claimId}`);
}

export interface OptionalHolidayClaim {
  id: string;
  holiday_id: string;
  employee_id: string;
  holiday_name: string;
  holiday_date: string;
  employee_name: string;
  created_at: string;
}

export async function listOptionalHolidayClaims(year: number): Promise<OptionalHolidayClaim[]> {
  const { data } = await apiClient.get<OptionalHolidayClaim[]>("/holidays/optional/claims", {
    params: { year },
  });
  return data;
}

export interface RegionalHolidayItem {
  name: string;
  date: string;
  is_optional: boolean;
}

export interface CountryRegionInfo {
  name: string;
  states: string[];
}

export async function getHolidayRegions(): Promise<Record<string, CountryRegionInfo>> {
  const { data } = await apiClient.get<Record<string, CountryRegionInfo>>("/holidays/regions");
  return data;
}

export async function previewRegionalHolidays(params?: {
  country?: string;
  state?: string;
  year?: number;
}): Promise<RegionalHolidayItem[]> {
  const { data } = await apiClient.get<RegionalHolidayItem[]>("/holidays/regional-preview", {
    params,
  });
  return data;
}

export async function importRegionalHolidays(params?: {
  country?: string;
  state?: string;
  year?: number;
}): Promise<HolidayImportResponse> {
  const { data } = await apiClient.post<HolidayImportResponse>("/holidays/import-regional", params || {});
  return data;
}

// --- Leave types (read-only here — routes 58-60 are page 26's job) --------

export interface LeaveType {
  id: string;
  name: string;
  code: string;
  annual_allowance: string;
  carry_forward_limit: string;
  max_consecutive_days: number | null;
  requires_approval: boolean;
  is_paid: boolean;
  is_encashable: boolean;
  is_active: boolean;
  // Leave policy (phase 7, package 7.3)
  accrual?: "yearly" | "monthly";
  year_end_action?: YearEndAction;
  carry_expiry_months?: number | null;
  negative_balance_limit?: string;
  sandwich_rule?: boolean;
  group_id?: string | null;
}

export type YearEndAction = "carry_forward_cap" | "carry_forward" | "lapse" | "encash";

export async function listLeaveTypes(): Promise<LeaveType[]> {
  const { data } = await apiClient.get<LeaveType[]>("/leave-types");
  return data;
}

// --- Leaves (routes 61-66) -------------------------------------------------

export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";

export interface Leave {
  id: string;
  employee_id: string;
  leave_type_id: string;
  start_date: string;
  end_date: string;
  total_days: string;
  is_half_day: boolean;
  half_day_session?: "first_half" | "second_half" | null;
  reason: string;
  status: LeaveStatus;
  approved_by: string | null;
  approved_at: string | null;
  rejection_reason: string | null;
  created_at: string;
}

export interface ListLeavesParams {
  employee_id?: string;
  status?: LeaveStatus;
  leave_type_id?: string;
  date_from?: string;
  date_to?: string;
  page: number;
  limit: number;
}

export async function listLeaves(params: ListLeavesParams): Promise<Page<Leave>> {
  const { data } = await apiClient.get<Page<Leave>>("/leaves", { params });
  return data;
}

export interface ApplyLeaveInput {
  employee_id?: string;
  leave_type_id: string;
  start_date: string;
  end_date: string;
  is_half_day?: boolean;
  half_day_session?: "first_half" | "second_half" | null;
  reason: string;
}

export async function applyLeave(input: ApplyLeaveInput): Promise<Leave> {
  const { data } = await apiClient.post<Leave>("/leaves", input);
  return data;
}

export async function decideLeave(
  id: string,
  status: "approved" | "rejected",
  rejectionReason?: string,
): Promise<Leave> {
  const { data } = await apiClient.put<Leave>(`/leaves/${id}`, {
    status,
    rejection_reason: rejectionReason,
  });
  return data;
}

export async function cancelLeave(id: string): Promise<Leave> {
  const { data } = await apiClient.delete<Leave>(`/leaves/${id}`);
  return data;
}

export interface LeaveBalance {
  leave_type_id: string;
  leave_type_name: string;
  year: number;
  opening_balance: string;
  allocated: string;
  used: string;
  encashed: string;
  available: string;
}

export async function getLeaveBalance(employeeId: string, year: number): Promise<LeaveBalance[]> {
  const { data } = await apiClient.get<LeaveBalance[]>(`/leaves/balance/${employeeId}`, { params: { year } });
  return data;
}

export async function seedLeaveBalances(employeeId: string, year?: number): Promise<LeaveBalance[]> {
  const { data } = await apiClient.post<LeaveBalance[]>("/leaves/balances/seed", {
    employee_id: employeeId,
    year,
  });
  return data;
}

// --- Policies (phase 7) ------------------------------------------------------

/** Package 25 (finding 7): a company creates its own leave type (route 58). */
export interface LeaveTypeCreateInput {
  name: string;
  code: string;
  annual_allowance: string;
  is_paid: boolean;
  is_encashable: boolean;
}

export async function createLeaveType(input: LeaveTypeCreateInput): Promise<LeaveType> {
  const { data } = await apiClient.post<LeaveType>("/leave-types", input);
  return data;
}

export async function updateLeaveType(id: string, input: Partial<LeaveType>): Promise<LeaveType> {
  const { data } = await apiClient.put<LeaveType>(`/leave-types/${id}`, input);
  return data;
}

export type PolicySystemRole = "owner" | "hr_admin" | "manager" | "employee";

export interface AttendancePolicy {
  id: string;
  name: string;
  /** Who it applies to: at most one of these is set; none means everyone. */
  group_id: string | null;
  employee_id: string | null;
  department_id: string | null;
  designation_id: string | null;
  grade_id: string | null;
  location_id: string | null;
  user_role: PolicySystemRole | null;
  priority: number;
  late_grace_minutes: number;
  late_marks_per_penalty: number;
  late_penalty_days: string;
  short_marks_per_penalty: number;
  short_penalty_days: string;
  missed_punch_penalty_days: string;
  deduct_leave_type_id: string | null;
}

export type AttendancePolicyInput = Omit<AttendancePolicy, "id">;

export async function listAttendancePolicies(): Promise<AttendancePolicy[]> {
  const { data } = await apiClient.get<AttendancePolicy[]>("/attendance-policies");
  return data;
}

export async function createAttendancePolicy(input: AttendancePolicyInput): Promise<AttendancePolicy> {
  const { data } = await apiClient.post<AttendancePolicy>("/attendance-policies", input);
  return data;
}

export async function updateAttendancePolicy(id: string, input: AttendancePolicyInput): Promise<AttendancePolicy> {
  const { data } = await apiClient.put<AttendancePolicy>(`/attendance-policies/${id}`, input);
  return data;
}

export async function deleteAttendancePolicy(id: string): Promise<void> {
  await apiClient.delete(`/attendance-policies/${id}`);
}

export interface AttendancePenalty {
  employee_id: string;
  /** Filled on the penalties list (GET /attendance-policies/penalties). */
  employee_name?: string | null;
  employee_code?: string | null;
  policy_id: string | null;
  kind: "late" | "short_hours" | "missed_punch";
  marks: number;
  dates: string[];
  days: string;
  leave_type_id: string | null;
  leave_days: string;
  lop_days: string;
}

/** A month's settled penalties. HR only: time_leave.attendance_policies, view, company. */
export async function listAttendancePenalties(year: number, month: number): Promise<AttendancePenalty[]> {
  const { data } = await apiClient.get<AttendancePenalty[]>("/attendance-policies/penalties", {
    params: { year, month },
  });
  return data;
}

export interface SettleResult {
  month: number;
  year: number;
  employees: number;
  penalties: AttendancePenalty[];
}

export async function settleAttendanceMonth(year: number, month: number): Promise<SettleResult> {
  const { data } = await apiClient.post<SettleResult>("/attendance-policies/settle", { year, month });
  return data;
}

export interface WorkCalendar {
  id: string;
  name: string;
  location_id: string;
  weekend_days: number[];
  saturday_off_weeks: number[];
  half_day_weekdays: number[];
}

export type WorkCalendarInput = Omit<WorkCalendar, "id">;

export async function listWorkCalendars(): Promise<WorkCalendar[]> {
  const { data } = await apiClient.get<WorkCalendar[]>("/work-calendars");
  return data;
}

export async function createWorkCalendar(input: WorkCalendarInput): Promise<WorkCalendar> {
  const { data } = await apiClient.post<WorkCalendar>("/work-calendars", input);
  return data;
}

export async function updateWorkCalendar(id: string, input: WorkCalendarInput): Promise<WorkCalendar> {
  const { data } = await apiClient.put<WorkCalendar>(`/work-calendars/${id}`, input);
  return data;
}

export async function deleteWorkCalendar(id: string): Promise<void> {
  await apiClient.delete(`/work-calendars/${id}`);
}

export interface LeaveYearPreview {
  current_start_month: number;
  start_month: number;
  current_year: number;
  effect: "unchanged" | "continues" | "closes_now" | "refused";
  current_year_ends: string | null;
  next_year_starts: string | null;
  possible_from: string | null;
  closing: {
    employee_id: string;
    employee_name: string;
    leave_type: string;
    unused: string;
    action: YearEndAction;
    carried: string;
    encashed: string;
    lapsed: string;
  }[];
}

export async function previewLeaveYearChange(startMonth: number): Promise<LeaveYearPreview> {
  const { data } = await apiClient.get<LeaveYearPreview>("/leave-year/change-preview", {
    params: { start_month: startMonth },
  });
  return data;
}

export async function changeLeaveYear(startMonth: number): Promise<LeaveYearPreview> {
  const { data } = await apiClient.post<LeaveYearPreview>("/leave-year/change", { start_month: startMonth });
  return data;
}

// --- WP37: rotations, roster and one-day overrides -------------------------------

/** One day of a rotation: a shift id, or null for a day off. */
export type RotationDay = string | null;

export interface ShiftRotation {
  id: string;
  name: string;
  pattern: RotationDay[];
  is_active: boolean;
  created_at: string;
}

export interface RotationAssignment {
  id: string;
  rotation_id: string;
  employee_id: string | null;
  department_id: string | null;
  group_id: string | null;
  anchor_date: string;
  effective_to: string | null;
}

/** Package 22 (O38): a draft or pending change laid over a roster cell. */
export interface RosterChange {
  id: string;
  kind: "assign" | "swap";
  status: "draft" | "pending";
  shift_id: string | null;
  shift_name: string | null;
  swap_id: string | null;
  /** The server says whether this person may approve it (Rule 14). */
  can_decide: boolean;
}

export interface RosterDay {
  date: string;
  shift_id: string | null;
  shift_name: string | null;
  /** "HH:MM:SS"; null on a day off. */
  start_time: string | null;
  end_time: string | null;
  /** O37: the shift ends the next day. */
  crosses_midnight: boolean;
  source: "override" | "direct" | "rotation" | null;
  day_off: boolean;
  /** Set when a day override decided this day: clearing it uses this id. */
  override_id?: string | null;
  change: RosterChange | null;
}

export interface RosterRow {
  employee_id: string;
  employee_name: string;
  employee_code: string | null;
  department_id: string | null;
  days: RosterDay[];
}

/** O39: every warning is worked out by the server. */
export interface RosterWarning {
  kind: "no_cover" | "min_rest" | "max_consecutive" | "unpublished";
  date: string;
  employee_id: string | null;
  employee_name: string | null;
  from_hour: number | null;
  to_hour: number | null;
  detail: string;
}

export interface RosterShift {
  id: string;
  name: string;
  start_time: string;
  end_time: string;
  crosses_midnight: boolean;
}

export interface Roster {
  start: string;
  end: string;
  rows: RosterRow[];
  warnings: RosterWarning[];
  shifts: RosterShift[];
  change_mode: "batch" | "immediate";
  draft_count: number;
  can_publish: boolean;
  night_window_start: string | null;
  night_window_end: string | null;
}

export interface RosterFilter {
  from: string;
  to: string;
  department_id?: string;
  location_id?: string;
  shift_id?: string;
}

export interface RosterChangeResult {
  id: string;
  employee_id: string;
  date: string;
  shift_id: string | null;
  kind: string;
  swap_id: string | null;
  status: string;
}

export async function listRotations(): Promise<ShiftRotation[]> {
  const { data } = await apiClient.get<ShiftRotation[]>("/shifts/rotations");
  return data;
}

export async function saveRotation(
  input: { name: string; pattern: RotationDay[]; is_active?: boolean },
  id?: string,
): Promise<ShiftRotation> {
  const { data } = id
    ? await apiClient.put<ShiftRotation>(`/shifts/rotations/${id}`, input)
    : await apiClient.post<ShiftRotation>("/shifts/rotations", input);
  return data;
}

export async function deleteRotation(id: string): Promise<void> {
  await apiClient.delete(`/shifts/rotations/${id}`);
}

export async function listRotationAssignments(): Promise<RotationAssignment[]> {
  const { data } = await apiClient.get<RotationAssignment[]>("/shifts/rotation-assignments");
  return data;
}

export async function assignRotation(input: {
  rotation_id: string;
  employee_id?: string;
  department_id?: string;
  group_id?: string;
  anchor_date: string;
  effective_to?: string | null;
}): Promise<RotationAssignment> {
  const { data } = await apiClient.post<RotationAssignment>("/shifts/rotation-assignments", input);
  return data;
}

export async function unassignRotation(id: string): Promise<void> {
  await apiClient.delete(`/shifts/rotation-assignments/${id}`);
}


export async function getRoster(filter: RosterFilter): Promise<Roster> {
  const { data } = await apiClient.get<Roster>("/shifts/roster", { params: filter });
  return data;
}

/** O38: drag to assign (a shift, or null for a day off) or drag to swap. */
export async function createRosterChange(
  input:
    | { kind: "assign"; employee_id: string; date: string; shift_id: string | null }
    | { kind: "swap"; employee_id: string; date: string; other_employee_id: string },
): Promise<RosterChangeResult[]> {
  const { data } = await apiClient.post<RosterChangeResult[]>("/shifts/roster/changes", input);
  return data;
}

export async function publishRoster(from: string, to: string): Promise<{ applied: number; pending: number }> {
  const { data } = await apiClient.post<{ applied: number; pending: number }>("/shifts/roster/publish", {
    from,
    to,
  });
  return data;
}

export async function discardRosterChange(id: string): Promise<void> {
  await apiClient.delete(`/shifts/roster/changes/${id}`);
}

export async function decideRosterChange(id: string, approve: boolean): Promise<RosterChangeResult[]> {
  const { data } = await apiClient.post<RosterChangeResult[]>(`/shifts/roster/changes/${id}/decide`, {
    approve,
  });
  return data;
}

/** Saves a CSV the server built (O41, O48). */
export async function downloadCsv(url: string, params: object, fallback: string): Promise<void> {
  const response = await apiClient.get<Blob>(url, { params, responseType: "blob" });
  const disposition = String(response.headers?.["content-disposition"] ?? "");
  const match = /filename="([^"]+)"/.exec(disposition);
  const href = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = href;
  link.setAttribute("download", match?.[1] ?? fallback);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(href);
}

export type ShiftViewMode = "list" | "timeline" | "calendar" | "roster";

export async function exportRoster(mode: ShiftViewMode, filter: RosterFilter): Promise<void> {
  await downloadCsv("/shifts/roster/export", { ...filter, mode }, `roster-${mode}.csv`);
}

// ── Package 22 Part B: the HR attendance report (O42-O48) ─────────────────────────────

export type ReportState =
  | "present"
  | "half_day"
  | "absent"
  | "leave"
  | "holiday"
  | "week_off"
  | "missed_punch"
  | "awaiting_correction"
  | "not_employed";

/** Decimals arrive as strings; the browser never adds them up. */
export interface ReportCell {
  date: string;
  state: ReportState;
  code: string;
  hours: string | null;
  lop: string;
  deferred: boolean;
}

export interface ReportRowTotals {
  present: string;
  absent: string;
  leave: string;
  lop: string;
  hours: string;
  overtime_hours: string;
}

export interface ReportRow {
  employee_id: string;
  employee_name: string;
  employee_code: string | null;
  department_id: string | null;
  cells: ReportCell[];
  totals: ReportRowTotals;
  /** O47: the LOP on this person's approved or paid run item, when the month has one. */
  run_lop_days: string | null;
  lop_differs: boolean;
}

export interface AttendanceReport {
  year: number;
  month: number;
  start: string;
  end: string;
  legend: { state: ReportState; code: string; label: string }[];
  rows: ReportRow[];
  column_totals: { date: string; present: string }[];
  finalized_run: boolean;
  total: number;
  page: number;
  limit: number;
  pages: number;
}

export interface ReportFilter {
  year: number;
  month: number;
  department_id?: string;
  location_id?: string;
  shift_id?: string;
  employment_type?: string;
  manager_id?: string;
}

export interface ReportDay {
  employee_id: string;
  employee_name: string;
  date: string;
  state: ReportState;
  code: string;
  hours: string | null;
  lop: string;
  paid_leave: string;
  deferred: boolean;
  check_in: string | null;
  check_out: string | null;
  punches: { at: string; direction: string; source: string }[];
  corrections: {
    requested_at: string;
    check_in: string | null;
    check_out: string | null;
    reason: string;
    status: string;
    decided_by: string | null;
    decided_at: string | null;
  }[];
  leaves: {
    leave_type: string;
    status: string;
    start_date: string;
    end_date: string;
    is_half_day: boolean;
    decided_by: string | null;
    decided_at: string | null;
  }[];
  trail: { at: string; event: string; by: string | null; note: string | null }[];
}

export async function getAttendanceReport(filter: ReportFilter, page: number, limit: number): Promise<AttendanceReport> {
  const res = await apiClient.get<AttendanceReport>("/attendance/report", { params: { ...filter, page, limit } });
  return res.data;
}

export async function getAttendanceReportDay(employeeId: string, date: string): Promise<ReportDay> {
  const res = await apiClient.get<ReportDay>("/attendance/report/day", { params: { employee_id: employeeId, date } });
  return res.data;
}

export async function exportAttendanceReport(filter: ReportFilter, layout: "grid" | "breakdown"): Promise<void> {
  await downloadCsv("/attendance/report/export", { ...filter, layout }, `attendance-${layout}.csv`);
}
