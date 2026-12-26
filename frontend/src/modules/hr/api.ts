import { apiClient } from "../../app/api-client";
import type { Page } from "../../shared/api/pagination";

export type EmploymentType = "full_time" | "part_time" | "contract" | "intern" | "freelancer";
export type InvitationStatus = "not_sent" | "sent" | "activated" | "expired";

export interface Department {
  id: string;
  name: string;
  code?: string | null;
  parent_id?: string | null;
  description: string | null;
  head_employee_id: string | null;
  employee_count: number;
  created_at: string;
  // WP39
  is_active?: boolean;
  deputy_head_employee_id?: string | null;
  cost_centre?: string | null;
  headcount_limit?: number | null;
  over_limit?: boolean;
  clearance_function?: "it" | "finance" | "hr" | null;
}

export interface DepartmentCreateInput {
  name: string;
  description?: string | null;
  code?: string | null;
  parent_id?: string | null;
  head_employee_id?: string | null;
  deputy_head_employee_id?: string | null;
  cost_centre?: string | null;
  headcount_limit?: number | null;
  clearance_function?: "it" | "finance" | "hr" | null;
}

export interface DepartmentUpdateInput {
  name?: string;
  description?: string | null;
  head_employee_id?: string | null;
  code?: string | null;
  parent_id?: string | null;
  deputy_head_employee_id?: string | null;
  cost_centre?: string | null;
  headcount_limit?: number | null;
  clearance_function?: "it" | "finance" | "hr" | null;
  is_active?: boolean;
}

export interface Employee {
  id: string;
  user_id: string | null;
  system_role?: string | null;
  employee_code: string;
  first_name: string;
  last_name: string | null;
  email: string;
  personal_email: string | null;
  phone: string | null;
  gender?: string | null;
  avatar_url?: string | null;
  avatar_raw_url?: string | null;
  avatar_crop_data?: { scale: number; rotate: number; pos: { x: number; y: number } } | null;
  avatar_visibility?: string;
  department_id: string | null;
  location_id: string | null;
  department_name: string | null;
  position: string | null;
  level: string | null;
  reporting_manager_id: string | null;
  second_reporting_manager_id?: string | null;
  employment_type: EmploymentType;
  hire_date: string;
  probation_end_date: string | null;
  probation_status?: string;
  notice_period_days?: number;
  attendance_pay_mode?: string | null;
  is_active: boolean;
  is_attendance_exempt?: boolean;
  invitation_status: InvitationStatus;
  resignation_status?: string;
  resignation_date?: string | null;
  last_working_date?: string | null;
  notice_waived?: boolean;
  notice_recovery_days?: number;
  pending_separation?: boolean;
  separation_type?: string | null;
  termination_reason?: string | null;
  severance_pay?: number | string | null;
  pending_reimbursements?: number | string | null;
  gratuity_bonus?: number | string | null;
  asset_deductions?: number | string | null;
  it_clearance?: boolean;
  hr_clearance?: boolean;
  finance_clearance?: boolean;
  fnf_settled_at?: string | null;
  company_id?: string | null;
  company_name?: string | null;
  manager_name?: string | null;
  manager_email?: string | null;
  manager_position?: string | null;
  second_manager_name?: string | null;
  /** WP34: last three characters of the tax identifier (India: PAN). */
  tax_id_last3?: string | null;
  created_at: string;
}

export interface EmployeeCreateInput {
  first_name: string;
  last_name?: string | null;
  email: string;
  personal_email?: string | null;
  phone?: string | null;
  gender?: string | null;
  avatar_url?: string | null;
  avatar_raw_url?: string | null;
  avatar_crop_data?: { scale: number; rotate: number; pos: { x: number; y: number } } | null;
  avatar_visibility?: string;
  department_id?: string | null;
  location_id?: string | null;
  position?: string | null;
  level?: string | null;
  reporting_manager_id?: string | null;
  second_reporting_manager_id?: string | null;
  employment_type?: EmploymentType;
  hire_date: string;
  probation_end_date?: string | null;
  notice_period_days?: number;
  /** Package 25 (finding 5): null follows the company's attendance.pay_mode setting. */
  attendance_pay_mode?: "fixed" | "hourly_prorata" | null;
  is_attendance_exempt?: boolean;
  company_id?: string | null;
  /** WP32: ISO 3166-1 alpha-2, chosen from `listNationalityOptions()`; null clears it. */
  nationality?: string | null;
}

/** WP32: the country list the server checks a nationality against. */
export interface NationalityOption {
  code: string;
  name: string;
}

export async function listNationalityOptions(): Promise<NationalityOption[]> {
  const { data } = await apiClient.get<NationalityOption[]>("/employees/nationality-options");
  return data;
}

/** WP32: personal data, on its own route: own, or an employee the caller's reach covers. */
export interface EmployeeNationality {
  employee_id: string;
  nationality: string | null;
  nationality_name: string | null;
}

export async function getEmployeeNationality(id: string): Promise<EmployeeNationality> {
  const { data } = await apiClient.get<EmployeeNationality>(`/employees/${id}/nationality`);
  return data;
}

export interface EmployeeUpdateInput {
  first_name?: string | null;
  last_name?: string | null;
  email?: string | null;
  personal_email?: string | null;
  phone?: string | null;
  gender?: string | null;
  avatar_url?: string | null;
  avatar_raw_url?: string | null;
  avatar_crop_data?: { scale: number; rotate: number; pos: { x: number; y: number } } | null;
  avatar_visibility?: string;
  department_id?: string | null;
  location_id?: string | null;
  position?: string | null;
  level?: string | null;
  reporting_manager_id?: string | null;
  second_reporting_manager_id?: string | null;
  employment_type?: EmploymentType;
  probation_end_date?: string | null;
  notice_period_days?: number;
  attendance_pay_mode?: string | null;
  is_attendance_exempt?: boolean;
  tax_id?: string | null;
}

export interface EmployeeCreateResponse extends Employee {
  invite: { sent_to: string; expires_at: string };
}

export interface ListEmployeesParams {
  q?: string;
  department_id?: string;
  company_id?: string;
  role?: string;
  system_role?: string;
  is_active?: boolean;
  level?: string;
  employment_type?: string;
  reporting_manager_id?: string;
  designation_id?: string;
  grade_id?: string;
  employment_type_id?: string;
  sort?: string;
  page?: number;
  limit?: number;
}

export async function listEmployees(params: ListEmployeesParams = {}): Promise<Page<Employee>> {
  const { data } = await apiClient.get<Page<Employee>>("/employees", { params });
  return data;
}

export async function getEmployee(id: string): Promise<Employee> {
  const { data } = await apiClient.get<Employee>(`/employees/${id}`);
  return data;
}

export interface EmployeePanRevealResult {
  employee_id: string;
  tax_id: string;
  tax_id_last3: string;
}

export async function revealEmployeePan(employeeId?: string): Promise<EmployeePanRevealResult> {
  const endpoint = employeeId ? `/employees/${employeeId}/pan/reveal` : "/employees/me/pan/reveal";
  const { data } = await apiClient.post<EmployeePanRevealResult>(endpoint);
  return data;
}

export async function getMyEmployee(): Promise<Employee> {
  const { data } = await apiClient.get<Employee>("/employees/me");
  return data;
}

export async function createEmployee(input: EmployeeCreateInput): Promise<EmployeeCreateResponse> {
  const { data } = await apiClient.post<EmployeeCreateResponse>("/employees", input);
  return data;
}

export async function updateEmployee(id: string, input: EmployeeUpdateInput): Promise<Employee> {
  const { data } = await apiClient.put<Employee>(`/employees/${id}`, input);
  return data;
}

export interface ManagerSearchResult {
  id: string;
  employee_code: string;
  first_name: string;
  last_name: string | null;
  email: string;
  position?: string | null;
  department_name?: string | null;
}

export async function searchManagers(q?: string, excludeId?: string): Promise<ManagerSearchResult[]> {
  const { data } = await apiClient.get<ManagerSearchResult[]>("/employees/managers/search", {
    params: { q, exclude_id: excludeId },
  });
  return data;
}

export async function deactivateEmployee(id: string): Promise<void> {
  await apiClient.delete(`/employees/${id}`);
}

export async function reactivateEmployee(id: string): Promise<Employee> {
  const { data } = await apiClient.post<Employee>(`/employees/${id}/reactivate`);
  return data;
}

export interface BulkActionItemReason {
  id: string;
  reason: string;
}

export interface BulkActionItemFailure {
  id: string;
  code: string;
  message: string;
}

export interface BulkActionResponse {
  requested: number;
  succeeded: string[];
  skipped: BulkActionItemReason[];
  failed: BulkActionItemFailure[];
}

export async function bulkDeactivateEmployees(employeeIds: string[]): Promise<BulkActionResponse> {
  const { data } = await apiClient.post<BulkActionResponse>("/employees/bulk/deactivate", {
    employee_ids: employeeIds,
  });
  return data;
}

export async function bulkReactivateEmployees(employeeIds: string[]): Promise<BulkActionResponse> {
  const { data } = await apiClient.post<BulkActionResponse>("/employees/bulk/reactivate", {
    employee_ids: employeeIds,
  });
  return data;
}

export async function bulkResendInviteEmployees(employeeIds: string[]): Promise<BulkActionResponse> {
  const { data } = await apiClient.post<BulkActionResponse>("/employees/bulk/resend-invite", {
    employee_ids: employeeIds,
  });
  return data;
}

export interface EmployeeExportRequestParams {
  q?: string;
  department_id?: string;
  is_active?: boolean;
  level?: string;
  employment_type?: EmploymentType;
  reporting_manager_id?: string;
  designation_id?: string;
  grade_id?: string;
  employment_type_id?: string;
  role?: string;
  employee_ids?: string[];
}

export interface EmployeeExportJobResponse {
  job_id: string;
}

import type { components } from "../../shared/api/types.gen";

export type JobStatusResponse = components["schemas"]["JobStatusResponse"];

export async function requestEmployeeExport(
  filters: EmployeeExportRequestParams = {}
): Promise<EmployeeExportJobResponse> {
  const { data } = await apiClient.post<EmployeeExportJobResponse>("/employees/export", filters);
  return data;
}

export async function getJobStatus(jobId: string): Promise<JobStatusResponse> {
  const { data } = await apiClient.get<JobStatusResponse>(`/jobs/${jobId}`);
  return data;
}

export async function downloadEmployeeExport(jobId: string, fileName = "employees.csv"): Promise<void> {
  const response = await apiClient.get<Blob>(`/employees/export/${jobId}/download`, {
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(new Blob([response.data], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", fileName);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

export async function resendInvite(id: string): Promise<EmployeeCreateResponse> {
  const { data } = await apiClient.post<EmployeeCreateResponse>(`/employees/${id}/resend-invite`);
  return data;
}

export interface ListDepartmentsParams {
  page?: number;
  limit?: number;
}

export async function listDepartments(params: ListDepartmentsParams = {}): Promise<Page<Department>> {
  const { data } = await apiClient.get<Page<Department>>("/departments", { params });
  return data;
}

export async function getDepartment(id: string): Promise<Department> {
  const { data } = await apiClient.get<Department>(`/departments/${id}`);
  return data;
}

export async function createDepartment(input: DepartmentCreateInput): Promise<Department> {
  const { data } = await apiClient.post<Department>("/departments", input);
  return data;
}

export async function updateDepartment(id: string, input: DepartmentUpdateInput): Promise<Department> {
  const { data } = await apiClient.put<Department>(`/departments/${id}`, input);
  return data;
}

export async function deleteDepartment(id: string): Promise<void> {
  await apiClient.delete(`/departments/${id}`);
}

export interface ResignationSubmitInput {
  resignation_date?: string;
  last_working_date?: string;
  reason?: string;
  reason_code?: string;
}

export interface ResignationApproveInput {
  approved: boolean;
  last_working_date?: string;
  notice_waived?: boolean;
  notice_recovery_days?: number;
}

export interface TerminationInput {
  termination_date: string;
  reason: string;
  reason_code?: string;
  /** Money as exact decimal text (e.g. "15000.50"); never a float. */
  severance_pay?: string;
  notice_pay_in_lieu?: string;
  notes?: string;
}

export interface FnFClearanceInput {
  it_clearance?: boolean;
  hr_clearance?: boolean;
  finance_clearance?: boolean;
  severance_pay?: number;
  pending_reimbursements?: number;
  gratuity_bonus?: number;
  asset_deductions?: number;
  mark_settled?: boolean;
}

export interface FnFSettlement {
  employee_id: string;
  employee_name: string;
  last_working_date: string;
  separation_type?: string | null;
  termination_reason?: string | null;
  notice_days_required: number;
  notice_days_served: number;
  notice_waived: boolean;
  notice_recovery_days: number;
  notice_recovery_amount: string | number;
  encashable_leave_days: string | number;
  leave_encashment_amount: string | number;
  unpaid_salary_days: number;
  unpaid_salary_amount: string | number;
  monthly_gross_salary?: string | number;
  per_day_salary?: string | number;
  severance_pay: string | number;
  pending_reimbursements: string | number;
  gratuity_bonus: string | number;
  asset_deductions: string | number;
  it_clearance: boolean;
  hr_clearance: boolean;
  finance_clearance: boolean;
  can_release_settlement: boolean;
  fnf_settled_at: string | null;
  resignation_status?: string;
  is_active?: boolean;
  total_settlement_amount: string | number;
  /** Package 25: the two subtotals, worked out on the server (null on an old snapshot). */
  total_additions?: string | number | null;
  total_deductions?: string | number | null;
}

export async function submitResignation(employeeId: string, input: ResignationSubmitInput): Promise<Employee> {
  const { data } = await apiClient.post<Employee>(`/employees/${employeeId}/resignation`, input);
  return data;
}

/** Withdraw a resignation (1.10): the employee while it is pending; HR also after approval. */
export async function withdrawResignation(employeeId: string): Promise<Employee> {
  const { data } = await apiClient.post<Employee>(`/employees/${employeeId}/resignation/withdraw`);
  return data;
}

/** "Exit scheduled" before the last working day of an approved exit, "Exited" from it on. */
export function exitStage(e: Pick<Employee, "resignation_status" | "last_working_date">, today = new Date()): "scheduled" | "exited" | null {
  if (e.resignation_status !== "approved" || !e.last_working_date) return null;
  const iso = today.toISOString().slice(0, 10);
  return e.last_working_date > iso ? "scheduled" : "exited";
}

export async function approveResignation(employeeId: string, input: ResignationApproveInput): Promise<Employee> {
  const { data } = await apiClient.put<Employee>(`/employees/${employeeId}/resignation/approve`, input);
  return data;
}

export async function terminateEmployee(employeeId: string, input: TerminationInput): Promise<Employee> {
  const { data } = await apiClient.post<Employee>(`/employees/${employeeId}/terminate`, input);
  return data;
}

export async function getFnFSettlement(employeeId: string): Promise<FnFSettlement> {
  const { data } = await apiClient.get<FnFSettlement>(`/employees/${employeeId}/fnf`);
  return data;
}

/** People in a notice period whose full and final settlement is not released yet. */
export interface FnFCase {
  id: string;
  employee_code: string;
  name: string;
  department_name: string | null;
  last_working_date: string | null;
  separation_type: string | null;
  it_clearance: boolean;
  hr_clearance: boolean;
  finance_clearance: boolean;
}

export async function listFnFCases(): Promise<FnFCase[]> {
  const { data } = await apiClient.get<{ items: FnFCase[] }>("/employees/fnf-cases", { params: { limit: 100 } });
  return data.items;
}

export async function updateFnFClearance(employeeId: string, input: FnFClearanceInput): Promise<FnFSettlement> {
  const { data } = await apiClient.put<FnFSettlement>(`/employees/${employeeId}/fnf/clearance`, input);
  return data;
}

export async function listResignations(): Promise<Employee[]> {
  const { data } = await apiClient.get<Employee[]>("/employees/resignations");
  return data;
}

export async function updateUserRole(userId: string, role: string): Promise<{ message: string }> {
  const { data } = await apiClient.patch<{ message: string }>(`/users/${userId}/role`, { role });
  return data;
}

// ── Groups (Spec 10.2c, phase 3) ─────────────────────────────────────────────

export type GroupField =
  | "department"
  | "location"
  | "employment_type"
  | "level"
  | "position"
  | "gender"
  | "reporting_manager";
export type GroupOperator = "in" | "not_in";
export type GroupMatch = "all" | "any";
export type GroupMemberMode = "include" | "exclude";

export interface GroupCondition {
  field: GroupField;
  operator: GroupOperator;
  values: string[];
}

export interface GroupNamedPerson {
  employee_id: string;
  mode: GroupMemberMode;
  name?: string;
  employee_code?: string;
}

export interface GroupDefinition {
  match: GroupMatch;
  conditions: GroupCondition[];
  members: { employee_id: string; mode: GroupMemberMode }[];
}

export interface GroupWriteInput extends GroupDefinition {
  name: string;
  description: string | null;
}

export interface GroupListItem {
  id: string;
  name: string;
  description: string | null;
  match: GroupMatch;
  is_system: boolean;
  member_count: number;
}

export interface Group extends GroupListItem {
  conditions: GroupCondition[];
  members: GroupNamedPerson[];
  created_at: string;
  updated_at: string;
}

export interface GroupMemberPreview {
  id: string;
  employee_code: string;
  name: string;
  department_id: string | null;
  position: string | null;
}

export async function listGroups(): Promise<GroupListItem[]> {
  const { data } = await apiClient.get<GroupListItem[]>("/groups");
  return data;
}

export async function getGroup(id: string): Promise<Group> {
  const { data } = await apiClient.get<Group>(`/groups/${id}`);
  return data;
}

export async function createGroup(input: GroupWriteInput): Promise<Group> {
  const { data } = await apiClient.post<Group>("/groups", input);
  return data;
}

export async function updateGroup(id: string, input: GroupWriteInput): Promise<Group> {
  const { data } = await apiClient.put<Group>(`/groups/${id}`, input);
  return data;
}

export async function deleteGroup(id: string): Promise<void> {
  await apiClient.delete(`/groups/${id}`);
}

export async function previewGroup(definition: GroupDefinition): Promise<Page<GroupMemberPreview>> {
  const { data } = await apiClient.post<Page<GroupMemberPreview>>("/groups/preview?limit=20", definition);
  return data;
}

export async function listGroupMembers(id: string): Promise<Page<GroupMemberPreview>> {
  const { data } = await apiClient.get<Page<GroupMemberPreview>>(`/groups/${id}/members?limit=20`);
  return data;
}

// ── Profile change requests (phase 4, package 4.3) ───────────────────────────

export interface ProfileChange {
  id: string;
  employee_id: string;
  fields: string[];
  changes: Record<string, string>;
  reason: string | null;
  status: "pending" | "approved" | "rejected" | "cancelled";
  created_at: string;
  decided_at: string | null;
}

export async function listMyProfileChanges(): Promise<ProfileChange[]> {
  const { data } = await apiClient.get<ProfileChange[]>("/profile-changes");
  return data;
}

export async function requestProfileChange(
  changes: Record<string, string>,
  reason: string | null,
): Promise<ProfileChange> {
  const { data } = await apiClient.post<ProfileChange>("/profile-changes", { changes, reason });
  return data;
}

export async function cancelProfileChange(id: string): Promise<ProfileChange> {
  const { data } = await apiClient.post<ProfileChange>(`/profile-changes/${id}/cancel`);
  return data;
}

// --- Letters (phase 6, package 6.4) ---

export type LetterType = "experience" | "relieving" | "bonafide" | "address_proof";

export interface LetterTypeInfo {
  key: LetterType;
  label: string;
  needs_purpose: boolean;
  for_former_employees: boolean;
}

export interface Letter {
  id: string;
  employee_id: string;
  employee_name: string;
  employee_code: string | null;
  letter_type: LetterType;
  purpose: string | null;
  status: "pending" | "issued" | "rejected" | "cancelled";
  created_at: string;
  decided_at: string | null;
  rejection_reason: string | null;
  subject: string | null;
  body: string | null;
}

export async function listLetterTypes(): Promise<LetterTypeInfo[]> {
  const { data } = await apiClient.get<LetterTypeInfo[]>("/letters/types");
  return data;
}

export async function listMyLetters(): Promise<Letter[]> {
  const { data } = await apiClient.get<Letter[]>("/letters");
  return data;
}

export async function requestLetter(letter_type: LetterType, purpose: string | null): Promise<Letter> {
  const { data } = await apiClient.post<Letter>("/letters", { letter_type, purpose });
  return data;
}

export async function cancelLetter(id: string): Promise<Letter> {
  const { data } = await apiClient.post<Letter>(`/letters/${id}/cancel`);
  return data;
}

export async function listLetterRequests(status?: Letter["status"]): Promise<Letter[]> {
  const { data } = await apiClient.get<Letter[]>("/letters/requests", { params: { status } });
  return data;
}

export async function issueLetter(id: string): Promise<Letter> {
  const { data } = await apiClient.post<Letter>(`/letters/requests/${id}/issue`);
  return data;
}

export async function rejectLetter(id: string, reason: string): Promise<Letter> {
  const { data } = await apiClient.post<Letter>(`/letters/requests/${id}/reject`, { reason });
  return data;
}

export async function issueLetterDirectly(
  employee_id: string,
  letter_type: LetterType,
  purpose: string | null,
): Promise<Letter> {
  const { data } = await apiClient.post<Letter>("/letters/issue", { employee_id, letter_type, purpose });
  return data;
}

export async function downloadLetter(id: string): Promise<void> {
  const response = await apiClient.get<Blob>(`/letters/${id}/pdf`, { responseType: "blob" });
  const disposition = String(response.headers?.["content-disposition"] ?? "");
  const match = /filename="([^"]+)"/.exec(disposition);
  const url = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", match?.[1] ?? "letter.pdf");
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

// --- Career history (phase 6, package 6.5) ---

export interface CareerEvent {
  field: "position" | "level" | "department" | "location";
  old_value: string | null;
  new_value: string | null;
  effective_date: string;
  recorded_at: string;
}

export async function getCareerHistory(employeeId: string): Promise<CareerEvent[]> {
  const { data } = await apiClient.get<CareerEvent[]>(`/employees/${employeeId}/career-history`);
  return data;
}

// --- Exit reasons (phase 6, offboarding) ---

export interface ExitReason {
  code: string;
  kind: "voluntary" | "involuntary";
  label: string;
}

export async function listExitReasons(): Promise<ExitReason[]> {
  const { data } = await apiClient.get<ExitReason[]>("/employees/exit-reasons");
  return data;
}

// --- Exit clearance checklists (phase 6, offboarding) ---

export type ClearanceFunction = "it" | "finance" | "hr";

export interface ChecklistItem {
  id: string;
  function: ClearanceFunction;
  label: string;
  department_id?: string | null;
  inherited?: boolean;
}

export interface CelebrationItem {
  employee_id: string;
  full_name: string;
  kind: "birthday" | "anniversary";
  date: string;
  years?: number | null;
}

export async function fetchCelebrations(days = 7): Promise<CelebrationItem[]> {
  const res = await apiClient.get<CelebrationItem[]>(`/people/celebrations?days=${days}`);
  return res.data;
}

export type PrivacyField = "birthday" | "work_anniversary" | "mobile_number";

/** One field of my privacy control. `choice` is null until I pick; `effective` is who
 * sees it now; `options` is empty when the company does not let me choose. */
export interface PrivacyFieldChoice {
  field: PrivacyField;
  choice: string | null;
  company_rule: string;
  effective: string;
  options: string[];
  labels: Record<string, string>;
}

export interface MyPrivacy {
  fields: PrivacyFieldChoice[];
}

export async function getMyPrivacy(): Promise<MyPrivacy> {
  const res = await apiClient.get<{ privacy: MyPrivacy }>("/me/contacts");
  return res.data.privacy;
}

export async function updateMyPrivacy(
  input: Partial<Record<PrivacyField, string>>,
): Promise<MyPrivacy> {
  const res = await apiClient.put<MyPrivacy>("/me/privacy", input);
  return res.data;
}

export interface EmployeeChecklistItem {
  item_id: string;
  function: ClearanceFunction;
  label: string;
  ticked: boolean;
  ticked_at: string | null;
}

export async function listChecklistItems(departmentId?: string | null): Promise<ChecklistItem[]> {
  const { data } = await apiClient.get<ChecklistItem[]>("/clearance-checklist", {
    params: departmentId ? { department_id: departmentId } : undefined,
  });
  return data;
}

export async function addChecklistItem(
  fn: ClearanceFunction,
  label: string,
  departmentId?: string | null
): Promise<ChecklistItem> {
  const { data } = await apiClient.post<ChecklistItem>("/clearance-checklist", {
    function: fn,
    label,
    ...(departmentId ? { department_id: departmentId } : {}),
  });
  return data;
}

export async function removeChecklistItem(id: string): Promise<void> {
  await apiClient.delete(`/clearance-checklist/${id}`);
}

export async function getEmployeeChecklist(employeeId: string): Promise<EmployeeChecklistItem[]> {
  const { data } = await apiClient.get<EmployeeChecklistItem[]>(`/employees/${employeeId}/clearance-checklist`);
  return data;
}

export async function tickChecklistItem(
  employeeId: string,
  itemId: string,
  ticked: boolean,
): Promise<EmployeeChecklistItem[]> {
  const { data } = await apiClient.put<EmployeeChecklistItem[]>(
    `/employees/${employeeId}/clearance-checklist/${itemId}`,
    { ticked },
  );
  return data;
}

// --- Org chart and probation history (package 1.10) ---

export interface OrgChartPerson {
  id: string;
  name: string;
  position: string | null;
  department: string | null;
  reporting_manager_id: string | null;
}

export async function getOrgChart(): Promise<OrgChartPerson[]> {
  const { data } = await apiClient.get<OrgChartPerson[]>("/employees/org-chart");
  return data;
}

export interface ProbationDecision {
  id: string;
  employee_id: string;
  outcome: string;
  previous_end_date: string;
  new_end_date: string | null;
  reason: string | null;
  decided_by: string;
  decided_at: string;
}

export async function getProbationHistory(employeeId: string): Promise<ProbationDecision[]> {
  const { data } = await apiClient.get<ProbationDecision[]>(`/employees/${employeeId}/probation-decisions`);
  return data;
}

// --- Clearance queue (package 1.10, closes the 2.6 gap) ---

export interface ClearanceQueueItem {
  id: string;
  employee_code: string;
  name: string;
  department_name: string | null;
  last_working_date: string | null;
  it_clearance: boolean;
  hr_clearance: boolean;
  finance_clearance: boolean;
  own_clearance_flag: boolean;
}

export async function listClearanceQueue(page = 1): Promise<Page<ClearanceQueueItem>> {
  const { data } = await apiClient.get<Page<ClearanceQueueItem>>("/employees/clearance-queue", { params: { page, limit: 50 } });
  return data;
}

// --- People lists: designations, grades, employment types (work prompt 24) ---

export type PeopleListKind = "designations" | "grades" | "employment-types";

export interface PeopleListItem {
  id: string;
  name: string;
  code: string | null;
  is_active: boolean;
  display_order: number;
  department_id: string | null;
  category: EmploymentType | null;
  in_use: number;
}

export interface PeopleListItemWrite {
  name?: string;
  code?: string | null;
  is_active?: boolean;
  department_id?: string | null;
  category?: EmploymentType;
}

export async function listPeopleList(kind: PeopleListKind): Promise<PeopleListItem[]> {
  const { data } = await apiClient.get<PeopleListItem[]>(`/people-lists/${kind}`);
  return data;
}

export async function createPeopleListItem(kind: PeopleListKind, body: PeopleListItemWrite): Promise<PeopleListItem> {
  const { data } = await apiClient.post<PeopleListItem>(`/people-lists/${kind}`, body);
  return data;
}

export async function updatePeopleListItem(
  kind: PeopleListKind,
  id: string,
  body: PeopleListItemWrite,
): Promise<PeopleListItem> {
  const { data } = await apiClient.patch<PeopleListItem>(`/people-lists/${kind}/${id}`, body);
  return data;
}

export async function reorderPeopleList(kind: PeopleListKind, ids: string[]): Promise<PeopleListItem[]> {
  const { data } = await apiClient.put<PeopleListItem[]>(`/people-lists/${kind}/order`, { ids });
  return data;
}

export async function deletePeopleListItem(kind: PeopleListKind, id: string): Promise<void> {
  await apiClient.delete(`/people-lists/${kind}/${id}`);
}

// --- Employee fields an owner controls (work prompt 25) ---

export type CustomFieldType = "text" | "number" | "date" | "dropdown" | "checkbox" | "file";

export interface FieldSection {
  key: string;
  name: string;
  display_order: number;
}

export interface EmployeeField {
  kind: "standard" | "custom";
  key: string;
  id: string | null;
  label: string;
  section: string;
  display_order: number;
  visible: boolean;
  mandatory: boolean;
  protected: boolean;
  field_type: CustomFieldType | null;
  options: string[] | null;
  is_active: boolean;
}

export interface EmployeeFieldLayout {
  sections: FieldSection[];
  fields: EmployeeField[];
  custom_field_limit: number;
}

export async function getEmployeeFields(): Promise<EmployeeFieldLayout> {
  const { data } = await apiClient.get<EmployeeFieldLayout>("/employee-fields");
  return data;
}

export async function updateStandardField(
  key: string,
  body: { visible?: boolean; mandatory?: boolean; section?: string },
): Promise<EmployeeField> {
  const { data } = await apiClient.patch<EmployeeField>(`/employee-fields/standard/${key}`, body);
  return data;
}

export async function createCustomField(body: {
  label: string;
  field_type: CustomFieldType;
  options?: string[];
  section: string;
  mandatory?: boolean;
}): Promise<EmployeeField> {
  const { data } = await apiClient.post<EmployeeField>("/employee-fields/custom", body);
  return data;
}

export async function updateCustomField(
  id: string,
  body: { label?: string; mandatory?: boolean; is_active?: boolean; section?: string; options?: string[] },
): Promise<EmployeeField> {
  const { data } = await apiClient.patch<EmployeeField>(`/employee-fields/custom/${id}`, body);
  return data;
}

export async function writeFieldOrder(
  items: { kind: "standard" | "custom"; key: string; section: string }[],
): Promise<EmployeeFieldLayout> {
  const { data } = await apiClient.put<EmployeeFieldLayout>("/employee-fields/order", { items });
  return data;
}

/** GET /employees/reports/attrition — exits in a date range, by reason (hr.attrition_report). */
export interface AttritionReport {
  date_from: string;
  date_to: string;
  total: number;
  by_reason: Array<{ code: string | null; label: string; kind: string | null; count: number }>;
}

export async function getAttritionReport(dateFrom: string, dateTo: string): Promise<AttritionReport> {
  const { data } = await apiClient.get<AttritionReport>("/employees/reports/attrition", {
    params: { date_from: dateFrom, date_to: dateTo },
  });
  return data;
}

// --- Package 25 phase 3 (finding 23): screens for routes that had none ---

export type ProbationOutcome = "confirmed" | "extended" | "not_confirmed";

/** HR decides a probation once its end date has passed (409 before that). */
export async function decideProbation(
  employeeId: string,
  input: { outcome: ProbationOutcome; new_end_date?: string; reason?: string },
): Promise<ProbationDecision> {
  const { data } = await apiClient.post<ProbationDecision>(
    `/employees/${employeeId}/probation-decision`,
    input,
  );
  return data;
}

/** The five profile-section tables (`/employees/{id}/{section}`). */
export type ProfileSectionKey = "addresses" | "emergency-contacts" | "skills" | "education" | "experience";

export type ProfileSectionEntry = Record<string, string | number | null> & {
  id: string;
  verification_status?: string;
};

export async function listSectionEntries(
  employeeId: string,
  section: ProfileSectionKey,
): Promise<ProfileSectionEntry[]> {
  const { data } = await apiClient.get<ProfileSectionEntry[]>(`/employees/${employeeId}/${section}`);
  return data;
}

export async function createSectionEntry(
  employeeId: string,
  section: ProfileSectionKey,
  body: Record<string, string | number | null>,
): Promise<ProfileSectionEntry> {
  const { data } = await apiClient.post<ProfileSectionEntry>(`/employees/${employeeId}/${section}`, body);
  return data;
}

export async function updateSectionEntry(
  employeeId: string,
  section: ProfileSectionKey,
  entryId: string,
  body: Record<string, string | number | null>,
): Promise<ProfileSectionEntry> {
  const { data } = await apiClient.put<ProfileSectionEntry>(
    `/employees/${employeeId}/${section}/${entryId}`,
    body,
  );
  return data;
}

export async function deleteSectionEntry(
  employeeId: string,
  section: ProfileSectionKey,
  entryId: string,
): Promise<void> {
  await apiClient.delete(`/employees/${employeeId}/${section}/${entryId}`);
}

/** HR marks an education or experience entry verified, or takes it back. */
export async function setSectionVerified(
  employeeId: string,
  section: "education" | "experience",
  entryId: string,
  verified: boolean,
): Promise<ProfileSectionEntry> {
  const { data } = await apiClient.post<ProfileSectionEntry>(
    `/employees/${employeeId}/${section}/${entryId}/${verified ? "verify" : "unverify"}`,
  );
  return data;
}

/** My extra personal emails and phones (`/me/contacts`). */
export interface MyContact {
  id: string;
  kind: "email" | "phone";
  value: string;
  label: string;
  is_primary: boolean;
  verified_at: string | null;
}

export interface MyContacts {
  emails: MyContact[];
  phones: MyContact[];
  self_edit_contacts: "off" | "direct" | "approval";
  max_personal_emails: number;
  max_phones: number;
}

export async function getMyContacts(): Promise<MyContacts> {
  const { data } = await apiClient.get<MyContacts>("/me/contacts");
  return data;
}

export async function addMyEmail(value: string, label: string): Promise<MyContact> {
  const { data } = await apiClient.post<MyContact>("/me/contacts/emails", { value, label });
  return data;
}

export async function verifyMyEmail(id: string, code: string): Promise<MyContact> {
  const { data } = await apiClient.post<MyContact>(`/me/contacts/emails/${id}/verify`, { code });
  return data;
}

export async function addMyPhone(value: string, label: string): Promise<MyContact> {
  const { data } = await apiClient.post<MyContact>("/me/contacts/phones", { value, label });
  return data;
}

export async function deleteMyContact(id: string): Promise<void> {
  await apiClient.delete(`/me/contacts/${id}`);
}

/** Owner/admin renames, adds or reorders the profile field sections. */
export async function writeFieldSections(
  sections: { key?: string | null; name: string }[],
): Promise<EmployeeFieldLayout> {
  const { data } = await apiClient.put<EmployeeFieldLayout>("/employee-fields/sections", { sections });
  return data;
}
