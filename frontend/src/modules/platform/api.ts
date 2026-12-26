import { apiClient } from "../../app/api-client";
import type { Page } from "../../shared/api/pagination";

/** Mirrors app/modules/platform/service.py's four `_*_data` methods
 * exactly (Spec 11.10) — one field set per role. Fields the backend
 * hardcodes to 0/None because the underlying table doesn't exist yet
 * (payroll, tasks) are deliberately NOT in these interfaces: a page that
 * rendered them would show "Pending reimbursements: 0" as if it were a
 * real count, not a forward dependency. */
export interface SuperAdminDashboardData {
  company_counts_by_status: Record<string, number>;
  pending_approvals: number;
  platform_user_count: number;
}

export interface HrAdminDashboardData {
  headcount: number;
  present_today: number;
  on_leave_today: number;
  pending_leave_requests: number;
  recent_hires: { id: string; first_name: string; last_name: string | null; hire_date: string }[];
  department_distribution: Record<string, number>;
}

export interface ManagerDashboardData {
  team_headcount: number;
  team_present_today: number;
  team_leave_requests_awaiting: number;
}

export interface EmployeeDashboardData {
  attendance_this_month: Record<string, number>;
  leave_balances: { leave_type_id: string; leave_type_name: string | null; available: string }[];
  pending_requests: number;
}

export type DashboardResponse =
  | { role: "super_admin"; generated_at: string; data: SuperAdminDashboardData }
  | { role: "owner"; generated_at: string; data: HrAdminDashboardData }
  | { role: "hr_admin"; generated_at: string; data: HrAdminDashboardData }
  | { role: "manager"; generated_at: string; data: ManagerDashboardData }
  | { role: "employee"; generated_at: string; data: EmployeeDashboardData };


export async function fetchDashboard(): Promise<DashboardResponse> {
  const { data } = await apiClient.get<DashboardResponse>("/dashboard");
  return data;
}

export interface Announcement {
  id: string;
  company_id: string;
  title: string;
  content: string;
  target_role: string;
  department_id?: string | null;
  group_id?: string | null;
  created_by?: string;
  expires_at?: string;
  created_at: string;
}

export async function fetchAnnouncements(): Promise<Announcement[]> {
  const { data } = await apiClient.get<Announcement[]>("/announcements");
  return data;
}

export async function createAnnouncement(payload: {
  title: string;
  content: string;
  target_role?: string;
  department_id?: string | null;
  group_id?: string | null;
  expires_at?: string;
}): Promise<Announcement> {
  const { data } = await apiClient.post<Announcement>("/announcements", payload);
  return data;
}

export async function deleteAnnouncement(id: string): Promise<void> {
  await apiClient.delete(`/announcements/${id}`);
}

export interface SearchResultItem {
  id: string;
  type: "employee" | "project" | "task";
  title: string;
  subtitle?: string;
  url: string | null;
}

export interface GlobalSearchResponse {
  query: string;
  total_results: number;
  results: SearchResultItem[];
}

export async function globalSearch(q: string): Promise<GlobalSearchResponse> {
  const { data } = await apiClient.get<GlobalSearchResponse>("/search", { params: { q } });
  return data;
}

export interface EmployeeDocument {
  id: string;
  company_id: string;
  employee_id: string;
  file_object_id: string;
  document_type: string;
  name: string;
  created_at: string;
  download_url?: string;
}

export async function fetchEmployeeDocuments(employeeId: string): Promise<EmployeeDocument[]> {
  const { data } = await apiClient.get<EmployeeDocument[]>(`/documents/${employeeId}`);
  return data;
}

export async function uploadFile(file: File): Promise<{ file_object_id: string; file_name: string; file_type: string; file_size: number }> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post("/files/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export const DOCUMENT_TYPES: Record<string, string> = {
  id_proof: "ID proof",
  address_proof: "Address proof",
  kyc: "KYC",
  offer_letter: "Offer letter",
  contract: "Contract",
  certificate: "Certificate",
  passport: "Passport",
  other: "Other",
};

/** The file types and size the server accepts for any upload (pdf, jpg, jpeg, png, docx; 25 MB). */
export const UPLOAD_ACCEPT = ".pdf,.jpg,.jpeg,.png,.docx";
export const UPLOAD_HINT = "PDF, JPG, PNG or DOCX, up to 25 MB";

export async function uploadEmployeeDocument(
  employeeId: string,
  input: { file: File; document_type: string; name: string },
): Promise<EmployeeDocument> {
  const formData = new FormData();
  formData.append("file", input.file);
  formData.append("document_type", input.document_type);
  formData.append("name", input.name);
  const { data } = await apiClient.post<EmployeeDocument>(`/documents/${employeeId}`, formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export function downloadEmployeeDocument(employeeId: string, documentId: string, fallback: string): Promise<void> {
  return saveCsv(`/documents/${employeeId}/${documentId}/download`, fallback);
}

export async function deleteEmployeeDocument(employeeId: string, documentId: string): Promise<void> {
  await apiClient.delete(`/documents/${employeeId}/${documentId}`);
}

export interface NotificationItem {
  id: string;
  type: string;
  title: string;
  message: string;
  action_url: string | null;
  entity_type: string | null;
  entity_id: string | null;
  is_read: boolean;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  page: number;
  limit: number;
  total: number;
  pages: number;
  has_next: boolean;
  unread_count: number;
}

export async function fetchNotifications(unreadOnly = false, limit = 15): Promise<NotificationListResponse> {
  const { data } = await apiClient.get<NotificationListResponse>("/notifications", {
    params: { unread_only: unreadOnly, limit },
  });
  return data;
}

export async function markNotificationRead(id: string): Promise<NotificationItem> {
  const { data } = await apiClient.put<NotificationItem>(`/notifications/${id}/read`);
  return data;
}

export async function markAllNotificationsRead(): Promise<{ marked_read: number }> {
  const { data } = await apiClient.put<{ marked_read: number }>("/notifications/read-all");
  return data;
}

export interface AuditLogItem {
  id: string;
  company_id: string | null;
  actor_user_id: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  user_agent: string | null;
  request_id: string | null;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogItem[];
  page: number;
  limit: number;
  total: number;
  pages: number;
  has_next: boolean;
}

export interface AuditLogFilters {
  action?: string;
  actor_email?: string;
  entity_type?: string;
  date_from?: string;
  date_to?: string;
}

export async function fetchAuditLogs(params?: AuditLogFilters & {
  page?: number;
  limit?: number;
}): Promise<AuditLogListResponse> {
  const { data } = await apiClient.get<AuditLogListResponse>("/audit-logs", { params });
  return data;
}

export async function requestAuditLogExport(payload?: AuditLogFilters): Promise<{ job_id: string }> {
  const { data } = await apiClient.post<{ job_id: string }>("/audit-logs/export", payload);
  return data;
}

export function downloadAuditLogExport(exportId: string): Promise<void> {
  return saveCsv(`/audit-logs/export/${exportId}/download`, "audit-log.csv");
}

export interface JobStatusResponse {
  job_id: string;
  status: "queued" | "started" | "success" | "failure";
  result?: {
    row_count?: number;
    expires_at?: string;
    [key: string]: unknown;
  } | null;
  error?: string | null;
}

export async function getJobStatus(jobId: string): Promise<JobStatusResponse> {
  const { data } = await apiClient.get<JobStatusResponse>(`/jobs/${jobId}`);
  return data;
}

// ── Platform Stats APIs (Super Admin) ─────────────────────────────────────────

export interface CompanyStatsItem {
  company_id: string;
  name: string;
  code: string;
  status: string;
  created_at: string;
  headcount: number;
  active_user_count: number;
  joiners_this_month: number;
  leavers_this_month: number;
  last_payroll_run_date?: string | null;
  most_recent_login?: string | null;
}

export async function listPlatformCompanyStats(params?: {
  page?: number;
  limit?: number;
  search?: string;
  status?: string;
  sort_by?: string;
  sort_dir?: string;
}): Promise<Page<CompanyStatsItem>> {
  const { data } = await apiClient.get<Page<CompanyStatsItem>>("/platform/stats/companies", {
    params: {
      page: params?.page ?? 1,
      limit: params?.limit ?? 15,
      search: params?.search || undefined,
      status: params?.status && params.status !== "all" ? params.status : undefined,
      sort_by: params?.sort_by ?? "name",
      sort_dir: params?.sort_dir ?? "asc",
    },
  });
  return data;
}

export interface PlatformOverviewStats {
  companies_by_status: Record<string, number>;
  companies_created_this_month: number;
  total_users: number;
  total_employees: number;
  total_net_paid_this_month: string;
  total_net_paid_last_month: string;
}

export async function fetchPlatformOverviewStats(): Promise<PlatformOverviewStats> {
  const { data } = await apiClient.get<PlatformOverviewStats>("/platform/stats/overview");
  return data;
}


// --- Platform statistics the dashboard had never called ---------------------
// These three routes have existed since the stats surface was built; nothing
// in the UI fetched them, which is why the super admin console looked bare.

export interface CompanyMonthlyPayrollStats {
  company_id: string;
  company_name: string;
  company_code: string;
  year: number;
  month: number;
  runs_by_status: Record<string, number>;
  total_employees_in_run: number;
  total_net_paid: string;
  total_employer_cost: string;
  total_statutory_contributions: string;
  currency?: string;
  number_locale?: string | null;
}

/** GET /platform/stats/payroll — one row per company per month. `from` and `to`
 * are "YYYY-MM"; leaving them out gives the most recent months the API holds. */
export async function listPlatformPayrollStats(params?: {
  page?: number;
  limit?: number;
  company_id?: string;
  from?: string;
  to?: string;
}): Promise<Page<CompanyMonthlyPayrollStats>> {
  const { data } = await apiClient.get<Page<CompanyMonthlyPayrollStats>>(
    "/platform/stats/payroll",
    {
      params: {
        page: params?.page ?? 1,
        limit: params?.limit ?? 100,
        company_id: params?.company_id || undefined,
        from: params?.from || undefined,
        to: params?.to || undefined,
      },
    }
  );
  return data;
}

export interface CompanyActivityStats {
  company_id: string;
  company_name: string;
  company_code: string;
  punch_count: number;
  leave_requests_by_status: Record<string, number>;
  pending_approvals: number;
  pending_regularizations: number;
  active_projects: number;
  approved_hours_logged: string;
}

/** GET /platform/stats/activity — is each company actually being used. */
export async function listPlatformActivityStats(params?: {
  page?: number;
  limit?: number;
}): Promise<Page<CompanyActivityStats>> {
  const { data } = await apiClient.get<Page<CompanyActivityStats>>("/platform/stats/activity", {
    params: { page: params?.page ?? 1, limit: params?.limit ?? 25 },
  });
  return data;
}

export interface PlatformHealth {
  jobs_by_status: Record<string, number>;
  job_failures_last_24h: number;
  rate_drafts_awaiting_verification: number;
  next_scheduled_rate_checks: Record<string, string>;
  storage_bytes_by_company: Record<string, number>;
  notification_backlog: number;
}

/** GET /platform/stats/platform-health — what an operator checks first. */
export async function fetchPlatformHealth(): Promise<PlatformHealth> {
  const { data } = await apiClient.get<PlatformHealth>("/platform/stats/platform-health");
  return data;
}

// ── Approvals (Spec 10.2d, phase 4) ──────────────────────────────────────────

export type ApprovalLevelKind = "reporting_manager" | "reporting_chain" | "department_head" | "role" | "employee";

export interface ApprovalLevel {
  kind: ApprovalLevelKind;
  role: "hr_admin" | "owner" | "manager" | null;
  employee_id: string | null;
  employee_name?: string | null;
}

export interface ApprovalFlow {
  id: string;
  form: string;
  name: string;
  group_id: string | null;
  group_name: string | null;
  position: number;
  turnaround_days: number | null;
  escalate_after_days: number | null;
  hr_can_always_decide: boolean;
  levels: ApprovalLevel[];
}

export interface ApprovalForm {
  key: string;
  label: string;
  description: string;
  default_levels: ApprovalLevel[];
  flows: ApprovalFlow[];
}

export interface ApprovalFlowInput {
  form: string;
  name: string;
  group_id: string | null;
  position: number;
  turnaround_days: number | null;
  escalate_after_days: number | null;
  hr_can_always_decide: boolean;
  levels: { kind: ApprovalLevelKind; role?: string | null; employee_id?: string | null }[];
}

export async function listApprovalForms(): Promise<ApprovalForm[]> {
  const { data } = await apiClient.get<ApprovalForm[]>("/approval-forms");
  return data;
}

export async function createApprovalFlow(input: ApprovalFlowInput): Promise<ApprovalFlow> {
  const { data } = await apiClient.post<ApprovalFlow>("/approval-flows", input);
  return data;
}

export async function updateApprovalFlow(id: string, input: ApprovalFlowInput): Promise<ApprovalFlow> {
  const { data } = await apiClient.put<ApprovalFlow>(`/approval-flows/${id}`, input);
  return data;
}

export async function deleteApprovalFlow(id: string): Promise<void> {
  await apiClient.delete(`/approval-flows/${id}`);
}

export interface ApprovalInboxItem {
  id: string;
  form: string;
  form_label: string;
  /** Set when this is here only because that person handed their approvals to me. */
  on_behalf_of?: string | null;
  entity_id: string;
  requester_employee_id: string;
  requester_name: string;
  requester_code: string;
  summary: string;
  level: number;
  level_count: number;
  created_at: string;
}

export async function getApprovalInbox(): Promise<ApprovalInboxItem[]> {
  const { data } = await apiClient.get<ApprovalInboxItem[]>("/approvals/inbox");
  return data;
}

// ── Approval delegation (SETTINGS_SPEC S41, package 25 phase 3 finding 25) ───────

/** The kinds a hand-over can cover: the approval forms (app/core/approval_forms.py)
 * plus "all". The server checks the value; this only labels the choices. */
export const DELEGATION_KINDS: { value: string; label: string }[] = [
  { value: "all", label: "All approvals" },
  { value: "leave", label: "Leave requests" },
  { value: "regularization", label: "Attendance corrections" },
  { value: "timesheet", label: "Timesheet entries" },
  { value: "goal", label: "Goals" },
  { value: "profile_change", label: "Profile change requests" },
  { value: "salary_revision", label: "Raises" },
];

export interface Delegation {
  id: string;
  delegator_id: string;
  delegator_name: string;
  delegate_id: string;
  delegate_name: string;
  approval_type: string;
  approval_label: string;
  start_date: string;
  end_date: string;
  ended_early_at: string | null;
  state: "upcoming" | "active" | "ended";
  created_at: string;
}

export interface DelegationInput {
  delegate_id: string;
  approval_type: string;
  start_date: string;
  end_date: string;
}

export async function listMyDelegations(): Promise<Delegation[]> {
  const { data } = await apiClient.get<Delegation[]>("/approvals/delegations/mine");
  return data;
}

/** HR level (platform.approvals view company): every hand-over in the company. */
export async function listCompanyDelegations(): Promise<Delegation[]> {
  const { data } = await apiClient.get<Delegation[]>("/approvals/delegations");
  return data;
}

export async function createDelegation(input: DelegationInput): Promise<Delegation> {
  const { data } = await apiClient.post<Delegation>("/approvals/delegations", input);
  return data;
}

export async function endDelegation(id: string): Promise<Delegation> {
  const { data } = await apiClient.post<Delegation>(`/approvals/delegations/${id}/end`);
  return data;
}

export async function decideApproval(
  id: string,
  approve: boolean,
  comment: string | null,
): Promise<{ id: string; outcome: string; status: string }> {
  const { data } = await apiClient.post(`/approvals/${id}/decision`, { approve, comment });
  return data;
}

// ── Templates and notifications (Spec 10.2e, 10.2f, phase 5) ─────────────────

export interface MergeField {
  name: string;
  description: string;
  sample: string;
}

export interface MessageTemplate {
  key: string;
  label: string;
  description: string;
  kind: string;
  fields: MergeField[];
  subject: string;
  body: string;
  default_subject: string;
  default_body: string;
  is_custom: boolean;
}

export async function listTemplates(): Promise<MessageTemplate[]> {
  const { data } = await apiClient.get<MessageTemplate[]>("/templates");
  return data;
}

export async function saveTemplate(key: string, subject: string, body: string): Promise<MessageTemplate> {
  const { data } = await apiClient.put<MessageTemplate>(`/templates/${key}`, { subject, body });
  return data;
}

export async function resetTemplate(key: string): Promise<MessageTemplate> {
  const { data } = await apiClient.delete<MessageTemplate>(`/templates/${key}`);
  return data;
}

export async function previewTemplate(
  key: string,
  subject: string,
  body: string,
): Promise<{ subject: string; text: string; html: string }> {
  const { data } = await apiClient.post(`/templates/${key}/preview`, { subject, body });
  return data;
}

export interface NotificationSwitch {
  recipient: string;
  in_app: boolean;
  email: boolean;
}

export interface NotificationEvent {
  key: string;
  module: string;
  label: string;
  has_in_app: boolean;
  has_email: boolean;
  email_template: string | null;
  switches: NotificationSwitch[];
}

export async function listNotificationEvents(): Promise<NotificationEvent[]> {
  const { data } = await apiClient.get<NotificationEvent[]>("/notification-events");
  return data;
}

export async function saveNotificationSwitches(
  changes: { event: string; recipient: string; in_app: boolean; email: boolean }[],
): Promise<NotificationEvent[]> {
  const { data } = await apiClient.put<NotificationEvent[]>("/notification-events", { changes });
  return data;
}

// --- Bulk import and export (phase 6, package 6.6) ---

export interface ImportColumn {
  name: string;
  label: string;
  required: boolean;
  hint: string;
  example: string;
}

export interface ImportForm {
  key: string;
  label: string;
  note: string;
  can_import: boolean;
  can_export: boolean;
  columns: ImportColumn[];
}

export interface ImportResult {
  rows: number;
  imported: number;
  failed: { row: number; errors: string[] }[];
}

export async function listImportForms(): Promise<ImportForm[]> {
  const { data } = await apiClient.get<ImportForm[]>("/imports/forms");
  return data;
}

export async function importFile(form: string, file: File): Promise<ImportResult> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post<ImportResult>(`/imports/${form}`, formData, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

async function saveCsv(path: string, fallback: string): Promise<void> {
  const response = await apiClient.get<Blob>(path, { responseType: "blob" });
  const disposition = String(response.headers?.["content-disposition"] ?? "");
  const match = /filename="([^"]+)"/.exec(disposition);
  const url = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", match?.[1] ?? fallback);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

export function downloadImportTemplate(form: string): Promise<void> {
  return saveCsv(`/imports/${form}/template`, `${form}-template.csv`);
}

export function downloadExport(form: string): Promise<void> {
  return saveCsv(`/imports/${form}/export`, `${form}.csv`);
}

// ── Dashboard layouts and calendar (package UI-03) ──────────────────────────

export type DashboardType = "employee" | "manager" | "hr" | "owner";

export interface DashboardCardSetting {
  id: string;
  visible: boolean;
}

export interface DashboardLayout {
  dashboard_type: DashboardType;
  /** Empty when the user never saved one: the page uses its own default order. */
  cards: DashboardCardSetting[];
  updated_at: string | null;
}

export async function getDashboardLayout(type: DashboardType): Promise<DashboardLayout> {
  const { data } = await apiClient.get<DashboardLayout>(`/dashboard-layouts/${type}`);
  return data;
}

export async function saveDashboardLayout(type: DashboardType, cards: DashboardCardSetting[]): Promise<DashboardLayout> {
  const { data } = await apiClient.put<DashboardLayout>(`/dashboard-layouts/${type}`, { cards });
  return data;
}

export type CalendarEventKind = "note" | "task" | "reminder" | "meeting" | "deadline";

export interface CalendarEvent {
  id: string;
  title: string;
  notes: string | null;
  event_date: string;
  event_time: string | null;
  kind: CalendarEventKind;
  remind_at: string | null;
  reminded_at: string | null;
  /** 9A H6: also emailed when it fires. */
  email_fallback?: boolean;
  created_at: string;
  updated_at: string;
}

export interface CalendarEventInput {
  title: string;
  notes?: string | null;
  event_date: string;
  event_time?: string | null;
  kind: CalendarEventKind;
  remind_at?: string | null;
  email_fallback?: boolean | null;
}

export async function listCalendarEvents(from: string, to: string): Promise<CalendarEvent[]> {
  const { data } = await apiClient.get<CalendarEvent[]>("/calendar-events", { params: { from, to } });
  return data;
}

/** Not-yet-fired reminders due within the next day, overdue ones included. */
export async function listPendingReminders(): Promise<CalendarEvent[]> {
  const { data } = await apiClient.get<CalendarEvent[]>("/calendar-events/reminders");
  return data;
}

/** Package 23 (box 16): my quiet hours, worked out by the server on my own clock. */
export interface QuietHoursState {
  enabled: boolean;
  active: boolean;
  timezone: string;
  start?: string | null;
  end?: string | null;
  days?: string | null;
}

export async function getQuietHours(): Promise<QuietHoursState> {
  const { data } = await apiClient.get<QuietHoursState>("/notifications/quiet-hours");
  return data;
}

export async function createCalendarEvent(input: CalendarEventInput): Promise<CalendarEvent> {
  const { data } = await apiClient.post<CalendarEvent>("/calendar-events", input);
  return data;
}

export async function updateCalendarEvent(id: string, input: Partial<CalendarEventInput>): Promise<CalendarEvent> {
  const { data } = await apiClient.patch<CalendarEvent>(`/calendar-events/${id}`, input);
  return data;
}

export async function deleteCalendarEvent(id: string): Promise<void> {
  await apiClient.delete(`/calendar-events/${id}`);
}

// ── Statutory rate changes: sources and drafts (super admin; package 25 phase 3) ─────
// GET/POST/PATCH /platform/rate-sources, /platform/rate-drafts* (require_platform_role).

export type RateSchemeGroup = "epf_esi" | "professional_tax" | "income_tax" | "social_security" | "other";
export type RateDraftKind = "statutory_rate" | "pt_slabs" | "tax_slabs" | "no_numbers";
export type RateDraftStatus = "pending" | "verified" | "approved" | "rejected";

export interface RateSource {
  id: string;
  country: string;
  state: string | null;
  scheme_group: RateSchemeGroup;
  title: string;
  source_url: string;
  interval_months: number;
  next_check_on: string;
  active: boolean;
  last_checked_on: string | null;
  last_result: string;
  content_hash: string | null;
}

export interface RateSourceInput {
  country: string;
  state?: string | null;
  scheme_group: RateSchemeGroup;
  title: string;
  source_url: string;
  interval_months: number;
  next_check_on: string;
  active?: boolean;
}

export type RateSourceUpdate = Partial<Pick<RateSource, "title" | "source_url" | "interval_months" | "next_check_on" | "active">>;

export interface RateDraftListItem {
  id: string;
  source_id: string | null;
  country: string;
  state: string | null;
  kind: RateDraftKind;
  status: RateDraftStatus;
  effective_from: string | null;
  reason: string;
  created_at: string;
}

export interface RateDraftDetail extends RateDraftListItem {
  proposed: Record<string, unknown> | null;
  fetched_sources: Record<string, unknown>[];
  created_by: string | null;
  verified_by: string | null;
  verified_at: string | null;
  sources_checked: string[] | null;
  approved_by: string | null;
  approved_at: string | null;
  decision_note: string | null;
  current: { statutory_rates: unknown[]; pt_slabs: unknown[]; tax_slabs: unknown[] };
  sources: { title?: string | null; url: string; fetched_at?: string | null; hash?: string | null }[];
}

export async function listRateSources(): Promise<Page<RateSource>> {
  const { data } = await apiClient.get<Page<RateSource>>("/platform/rate-sources", { params: { limit: 100 } });
  return data;
}

export async function createRateSource(input: RateSourceInput): Promise<RateSource> {
  const { data } = await apiClient.post<RateSource>("/platform/rate-sources", input);
  return data;
}

export async function updateRateSource(id: string, input: RateSourceUpdate): Promise<RateSource> {
  const { data } = await apiClient.patch<RateSource>(`/platform/rate-sources/${id}`, input);
  return data;
}

export async function listRateDrafts(status?: RateDraftStatus): Promise<Page<RateDraftListItem>> {
  const { data } = await apiClient.get<Page<RateDraftListItem>>("/platform/rate-drafts", {
    params: { status, limit: 100 },
  });
  return data;
}

export async function getRateDraft(id: string): Promise<RateDraftDetail> {
  const { data } = await apiClient.get<RateDraftDetail>(`/platform/rate-drafts/${id}`);
  return data;
}

export async function updateRateDraft(
  id: string,
  input: { kind?: RateDraftKind; reason?: string; proposed?: Record<string, unknown> | null },
): Promise<RateDraftDetail> {
  const { data } = await apiClient.put<RateDraftDetail>(`/platform/rate-drafts/${id}`, input);
  return data;
}

export async function verifyRateDraft(id: string, sourcesChecked: string[]): Promise<RateDraftDetail> {
  const { data } = await apiClient.post<RateDraftDetail>(`/platform/rate-drafts/${id}/verify`, {
    sources_checked: sourcesChecked,
  });
  return data;
}

export async function approveRateDraft(id: string): Promise<RateDraftDetail> {
  const { data } = await apiClient.post<RateDraftDetail>(`/platform/rate-drafts/${id}/approve`, {});
  return data;
}

export async function rejectRateDraft(id: string, note: string): Promise<RateDraftDetail> {
  const { data } = await apiClient.post<RateDraftDetail>(`/platform/rate-drafts/${id}/reject`, { note });
  return data;
}
