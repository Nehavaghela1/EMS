import { apiClient } from "../../app/api-client";
import type { EmploymentType } from "../hr/api";

/**
 * Package 21: onboarding (candidates, invites, templates, tasks). The shapes mirror
 * `app/modules/onboarding/schemas.py` field for field. No response carries an invite
 * secret (O13); the public `/join` calls send it in the request body only.
 */

export type CandidateStatus =
  | "draft"
  | "invited"
  | "details_submitted"
  | "documents_verified"
  | "converted"
  | "withdrawn";
export type InviteTiming = "now" | "week_before_joining" | "day_before_joining" | "on_date";
export type InviteOutcome = "sent" | "scheduled" | "failed" | "skipped";
export type OwnerRole = "hr" | "manager" | "new_joiner" | "admin";
export type TaskTrigger = "invite" | "conversion";
export type TaskStatus = "open" | "done" | "skipped";
export type DocumentStatus = "required" | "uploaded" | "verified" | "rejected";
export type InviteStatus = "scheduled" | "sent" | "failed" | "cancelled";

export const CANDIDATE_STATUS_LABELS: Record<CandidateStatus, string> = {
  draft: "Draft",
  invited: "Invited",
  details_submitted: "Details submitted",
  documents_verified: "Documents verified",
  converted: "Converted to employee",
  withdrawn: "Withdrawn",
};

export const INVITE_TIMING_LABELS: Record<InviteTiming, string> = {
  now: "Send now",
  week_before_joining: "A week before joining",
  day_before_joining: "The day before joining",
  on_date: "On a date I choose",
};

export const OWNER_ROLE_LABELS: Record<OwnerRole, string> = {
  hr: "HR",
  manager: "Manager",
  new_joiner: "New joiner",
  admin: "Admin",
};

export interface Candidate {
  id: string;
  first_name: string;
  last_name: string | null;
  full_name: string;
  email: string;
  work_email: string | null;
  phone: string | null;
  position: string | null;
  department_id: string | null;
  department_name: string | null;
  location_id: string | null;
  location_name: string | null;
  designation_id: string | null;
  employment_type: string;
  reporting_manager_id: string | null;
  reporting_manager_name: string | null;
  buddy_employee_id: string | null;
  buddy_name: string | null;
  joining_date: string;
  status: CandidateStatus;
  withdrawn_reason: string | null;
  invite_count: number;
  last_invited_at: string | null;
  scheduled_invite_on: string | null;
  invite_link_expires_at: string | null;
  details_submitted_at: string | null;
  employee_id: string | null;
  converted_at: string | null;
  documents_verified: number;
  documents_mandatory: number;
  tasks_open: number;
  created_at: string;
}

export interface CandidateDocument {
  id: string;
  document_type: string;
  label: string;
  is_mandatory: boolean;
  status: DocumentStatus;
  file_name: string | null;
  uploaded_at: string | null;
  rejection_reason: string | null;
  reviewed_at: string | null;
}

export interface CandidateTask {
  id: string;
  candidate_id: string;
  candidate_name: string;
  title: string;
  owner_role: OwnerRole;
  due_date: string;
  blocks_conversion: boolean;
  status: TaskStatus;
  completed_at: string | null;
  can_update: boolean;
}

export interface Invite {
  id: string;
  candidate_id: string;
  candidate_name: string;
  status: InviteStatus;
  is_reinvite: boolean;
  scheduled_for: string | null;
  sent_at: string | null;
  sent_to: string | null;
  failure_reason: string | null;
  template_name: string | null;
  created_at: string;
  cancelled_at: string | null;
}

export interface ConversionCheck {
  allowed: boolean;
  opens_on: string | null;
  blockers: string[];
  warnings: string[];
}

export interface CandidateDetail extends Candidate {
  details: Record<string, string>;
  detail_fields: Record<string, string>;
  documents: CandidateDocument[];
  tasks: CandidateTask[];
  invites: Invite[];
  conversion: ConversionCheck;
  can_edit: boolean;
  can_invite: boolean;
  can_verify_documents: boolean;
}

export interface CandidateCreateInput {
  first_name: string;
  last_name?: string | null;
  email: string;
  work_email?: string | null;
  phone?: string | null;
  position?: string | null;
  department_id?: string | null;
  location_id?: string | null;
  designation_id?: string | null;
  employment_type?: EmploymentType;
  reporting_manager_id?: string | null;
  joining_date: string;
}

export interface CandidateUpdateInput extends Partial<CandidateCreateInput> {
  buddy_employee_id?: string | null;
}

export interface CandidateListParams {
  q?: string;
  status?: CandidateStatus;
  department_id?: string;
  joining_from?: string;
  joining_to?: string;
}

export interface ConvertResponse {
  candidate_id: string;
  employee_id: string;
  employee_code: string;
  activation_sent_to: string;
}

export interface InviteRequest {
  candidate_ids: string[];
  timing: InviteTiming;
  send_on?: string | null;
  template_id?: string | null;
}

export interface InviteRowResult {
  candidate_id: string;
  candidate_name: string | null;
  outcome: InviteOutcome;
  reason: string | null;
  invite_count: number | null;
  last_invited_at: string | null;
  scheduled_for: string | null;
}

export interface InviteBatchResult {
  requested: number;
  sent: number;
  scheduled: number;
  failed: number;
  skipped: number;
  results: InviteRowResult[];
}

export interface MergeField {
  name: string;
  description: string;
}

export interface InviteTemplate {
  id: string;
  name: string;
  subject: string;
  body: string;
  is_default: boolean;
  updated_at: string | null;
}

export interface InviteTemplateList {
  fields: MergeField[];
  builtin_subject: string;
  builtin_body: string;
  templates: InviteTemplate[];
}

export interface InviteTemplateInput {
  name: string;
  subject: string;
  body: string;
}

export interface PreviewOut {
  to: string;
  subject: string;
  body: string;
}

export interface TaskTemplateInput {
  title: string;
  description?: string | null;
  owner_role: OwnerRole;
  due_offset_days: number;
  blocks_conversion: boolean;
  trigger: TaskTrigger;
  department_id?: string | null;
  designation_id?: string | null;
  sort_order?: number;
  is_active?: boolean;
}

export interface TaskTemplate {
  id: string;
  title: string;
  description: string | null;
  owner_role: OwnerRole;
  due_offset_days: number;
  blocks_conversion: boolean;
  trigger: TaskTrigger;
  department_id: string | null;
  designation_id: string | null;
  sort_order: number;
  is_active: boolean;
}

export interface OnboardingConfig {
  default_invite_timing: string;
  buddy_rule: string;
  document_verifier: string;
  document_types: Record<string, string>;
  max_invite_batch: number;
}

const BASE = "/onboarding";

export async function getOnboardingConfig(): Promise<OnboardingConfig> {
  const { data } = await apiClient.get<OnboardingConfig>(`${BASE}/config`);
  return data;
}

/** Only the filters that are set go to the server. */
function cleanParams(params: CandidateListParams): CandidateListParams {
  const out: CandidateListParams = {};
  if (params.q && params.q.trim()) out.q = params.q.trim();
  if (params.status) out.status = params.status;
  if (params.department_id) out.department_id = params.department_id;
  if (params.joining_from) out.joining_from = params.joining_from;
  if (params.joining_to) out.joining_to = params.joining_to;
  return out;
}

export async function listCandidates(params: CandidateListParams = {}): Promise<Candidate[]> {
  const { data } = await apiClient.get<Candidate[]>(`${BASE}/candidates`, { params: cleanParams(params) });
  return data;
}

export async function getCandidate(id: string): Promise<CandidateDetail> {
  const { data } = await apiClient.get<CandidateDetail>(`${BASE}/candidates/${id}`);
  return data;
}

export async function createCandidate(input: CandidateCreateInput): Promise<CandidateDetail> {
  const { data } = await apiClient.post<CandidateDetail>(`${BASE}/candidates`, input);
  return data;
}

export async function updateCandidate(id: string, input: CandidateUpdateInput): Promise<CandidateDetail> {
  const { data } = await apiClient.patch<CandidateDetail>(`${BASE}/candidates/${id}`, input);
  return data;
}

export async function withdrawCandidate(id: string, reason: string): Promise<CandidateDetail> {
  const { data } = await apiClient.post<CandidateDetail>(`${BASE}/candidates/${id}/withdraw`, { reason });
  return data;
}

export async function convertCandidate(id: string, confirmWarnings = false): Promise<ConvertResponse> {
  const { data } = await apiClient.post<ConvertResponse>(`${BASE}/candidates/${id}/convert`, {
    confirm_warnings: confirmWarnings,
  });
  return data;
}

export async function verifyCandidateDocument(candidateId: string, documentId: string): Promise<CandidateDetail> {
  const { data } = await apiClient.post<CandidateDetail>(
    `${BASE}/candidates/${candidateId}/documents/${documentId}/verify`,
  );
  return data;
}

export async function rejectCandidateDocument(
  candidateId: string,
  documentId: string,
  reason: string,
): Promise<CandidateDetail> {
  const { data } = await apiClient.post<CandidateDetail>(
    `${BASE}/candidates/${candidateId}/documents/${documentId}/reject`,
    { reason },
  );
  return data;
}

export async function uploadCandidateDocument(
  candidateId: string,
  documentId: string,
  file: File,
): Promise<CandidateDetail> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await apiClient.post<CandidateDetail>(
    `${BASE}/candidates/${candidateId}/documents/${documentId}/upload`,
    form,
  );
  return data;
}

/** Opens an uploaded document in a new tab (the file route needs the signed-in header,
 * so it is fetched here rather than linked). */
export async function openCandidateDocument(candidateId: string, documentId: string): Promise<void> {
  const response = await apiClient.get<Blob>(`${BASE}/candidates/${candidateId}/documents/${documentId}/file`, {
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(response.data);
  window.open(url, "_blank", "noopener");
  window.setTimeout(() => window.URL.revokeObjectURL(url), 60_000);
}

export async function listOnboardingTasks(status?: TaskStatus): Promise<CandidateTask[]> {
  const { data } = await apiClient.get<CandidateTask[]>(`${BASE}/tasks`, { params: status ? { status } : {} });
  return data;
}

export async function setOnboardingTaskStatus(taskId: string, status: TaskStatus): Promise<CandidateTask> {
  const { data } = await apiClient.put<CandidateTask>(`${BASE}/tasks/${taskId}/status`, { status });
  return data;
}

export async function inviteCandidates(input: InviteRequest): Promise<InviteBatchResult> {
  const body: InviteRequest = { candidate_ids: input.candidate_ids, timing: input.timing };
  if (input.timing === "on_date") body.send_on = input.send_on ?? null;
  if (input.template_id) body.template_id = input.template_id;
  const { data } = await apiClient.post<InviteBatchResult>(`${BASE}/invites`, body);
  return data;
}

export async function listInvites(status?: InviteStatus): Promise<Invite[]> {
  const { data } = await apiClient.get<Invite[]>(`${BASE}/invites`, { params: status ? { status } : {} });
  return data;
}

export async function cancelInvite(id: string): Promise<Invite> {
  const { data } = await apiClient.post<Invite>(`${BASE}/invites/${id}/cancel`);
  return data;
}

export async function listInviteTemplates(): Promise<InviteTemplateList> {
  const { data } = await apiClient.get<InviteTemplateList>(`${BASE}/invite-templates`);
  return data;
}

export async function previewInviteTemplate(input: {
  candidate_id: string;
  subject: string;
  body: string;
}): Promise<PreviewOut> {
  const { data } = await apiClient.post<PreviewOut>(`${BASE}/invite-templates/preview`, input);
  return data;
}

export async function createInviteTemplate(input: InviteTemplateInput): Promise<InviteTemplate> {
  const { data } = await apiClient.post<InviteTemplate>(`${BASE}/invite-templates`, input);
  return data;
}

export async function updateInviteTemplate(id: string, input: InviteTemplateInput): Promise<InviteTemplate> {
  const { data } = await apiClient.put<InviteTemplate>(`${BASE}/invite-templates/${id}`, input);
  return data;
}

export async function makeInviteTemplateDefault(id: string): Promise<InviteTemplate> {
  const { data } = await apiClient.post<InviteTemplate>(`${BASE}/invite-templates/${id}/default`);
  return data;
}

export async function deleteInviteTemplate(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/invite-templates/${id}`);
}

export async function listTaskTemplates(): Promise<TaskTemplate[]> {
  const { data } = await apiClient.get<TaskTemplate[]>(`${BASE}/task-templates`);
  return data;
}

export async function createTaskTemplate(input: TaskTemplateInput): Promise<TaskTemplate> {
  const { data } = await apiClient.post<TaskTemplate>(`${BASE}/task-templates`, input);
  return data;
}

export async function updateTaskTemplate(id: string, input: TaskTemplateInput): Promise<TaskTemplate> {
  const { data } = await apiClient.put<TaskTemplate>(`${BASE}/task-templates/${id}`, input);
  return data;
}

export async function deleteTaskTemplate(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/task-templates/${id}`);
}

// -- the candidate's own pre-joining form (public; the invite secret goes in the body) --

export interface JoinDocument {
  id: string;
  document_type: string;
  label: string;
  is_mandatory: boolean;
  status: DocumentStatus;
  rejection_reason: string | null;
}

export interface JoinView {
  first_name: string;
  company_name: string;
  joining_date: string;
  position: string | null;
  status: CandidateStatus;
  phone: string | null;
  details: Record<string, string>;
  detail_fields: Record<string, string>;
  required_details: string[];
  documents: JoinDocument[];
  can_submit: boolean;
}

export async function joinView(token: string): Promise<JoinView> {
  const { data } = await apiClient.post<JoinView>(`${BASE}/join/view`, { token });
  return data;
}

export async function joinSubmitDetails(input: {
  token: string;
  phone: string | null;
  details: Record<string, string>;
}): Promise<JoinView> {
  const { data } = await apiClient.post<JoinView>(`${BASE}/join/details`, input);
  return data;
}

export async function joinUpload(token: string, documentId: string, file: File): Promise<JoinView> {
  const form = new FormData();
  form.append("token", token);
  form.append("document_id", documentId);
  form.append("file", file);
  const { data } = await apiClient.post<JoinView>(`${BASE}/join/upload`, form);
  return data;
}
