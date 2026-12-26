import { apiClient } from '../../../app/api-client';

/** Package 10: running an appraisal cycle. Every score, count and money figure here is
 * computed by the server (Rule 13); the screens only show it. */

export type CycleKind = 'appraisal' | 'hike';
export type CycleState = 'draft' | 'submitted' | 'running' | 'published' | 'closed';
export type FormType = 'self' | 'multi_rater' | 'manager';
export type PeriodKey =
  | 'process'
  | 'self'
  | 'multi_rater_selection'
  | 'multi_rater_feedback'
  | 'manager'
  | 'normalization'
  | 'hike'
  | 'publish';

export interface Period {
  start: string;
  end: string;
}

export interface Criterion {
  field: string;
  op: 'in' | 'on_or_before' | 'on_or_after';
  values: string[];
}

export interface CriteriaField {
  field: string;
  label: string;
  kind: 'date' | 'list';
}

export interface CycleStep {
  key: string;
  number: number;
  title: string;
  completed: boolean;
  reason: string | null;
}

export interface SectionConfig {
  review_type: FormType;
  method: string;
  enabled: boolean;
  has_ratings: boolean;
  has_comments: boolean;
  ratings_mandatory: boolean;
  comments_mandatory: boolean;
  display_order: number;
}

export interface BandConfig {
  name: string;
  min: string;
  max: string;
}

export interface CycleConfig {
  template_name: string | null;
  modules: Record<'self' | 'multi_rater' | 'manager' | 'normalization' | 'hike', boolean>;
  sections: SectionConfig[];
  weights_enabled: boolean;
  weights: Record<string, string>;
  rating: {
    type: string;
    decimal_places: number;
    allow_na: boolean;
    round_off: boolean;
    scale_max: string;
    bands: BandConfig[];
  };
  include_empty_modules: boolean;
  reviewer_levels: { level_order: number; source: string; depth: number; requires_approval: boolean }[];
  multi_rater: {
    selected_by: string;
    min: number;
    max: number;
    can_view_self_appraisal: boolean;
    mode: 'peer' | '360';
    reach: 'department' | 'organization';
  };
  normalization_distribution: Record<string, string | number>;
  publish: { mode: string; outcomes: Record<string, unknown> };
  hide_score: Record<'appraisee' | 'multi_rater' | 'reviewer', boolean>;
  min_comment_length: number;
  hide_self_until_published: boolean;
}

export interface CycleProgress {
  self_submitted: number;
  multi_rater_submitted: number;
  reviews_complete: number;
  published: number;
}

export interface Cycle {
  id: string;
  name: string;
  kind: CycleKind;
  source: 'template' | 'scratch' | null;
  template_id: string | null;
  start_date: string;
  end_date: string;
  note: string | null;
  guideline_document_url: string | null;
  applicability: Criterion[];
  salary_currency: string | null;
  default_hike_percent: string | null;
  periods: Partial<Record<PeriodKey, Period>>;
  hike_push_at: string | null;
  hike_pushed_at: string | null;
  anonymity_allowed: boolean;
  rating_lock: boolean;
  config: CycleConfig;
  state: CycleState;
  submitted_at: string | null;
  started_at: string | null;
  published_at: string | null;
  steps: CycleStep[];
  can_submit: boolean;
  submit_blocked_reason: string | null;
  population: number;
  progress: CycleProgress;
}

export interface CycleListItem {
  id: string;
  name: string;
  kind: CycleKind;
  state: CycleState;
  start_date: string;
  end_date: string;
  population: number;
  progress: CycleProgress;
}

export interface CycleCreate {
  name: string;
  kind: CycleKind;
  template_id: string | null;
  start_date: string;
  end_date: string;
  note?: string | null;
}

export interface CycleUpdate {
  name?: string;
  note?: string | null;
  start_date?: string;
  end_date?: string;
  guideline_document_url?: string | null;
  applicability?: Criterion[];
  salary_currency?: string | null;
  default_hike_percent?: string | null;
  periods?: Partial<Record<PeriodKey, Period | null>>;
  hike_push_at?: string | null;
  anonymity_allowed?: boolean;
  rating_lock?: boolean;
  config?: Partial<CycleConfig>;
}

export interface RosterRow {
  employee_id: string;
  employee_code: string;
  name: string;
  source: 'criteria' | 'manual';
  excluded: boolean;
}

export interface ReviewerRow {
  employee_id: string;
  level_order: number;
  reviewer_employee_id: string;
  reviewer_name: string;
  assigned_by: 'rule' | 'admin';
}

export interface HikeBudget {
  population: number;
  without_salary: number;
  total_salary: string;
  total_hike: string;
  total_after: string;
  currency: string | null;
}

export interface HikeRow {
  employee_id: string;
  name: string;
  current_ctc: string;
  hike_percent: string;
  new_ctc: string;
  status: 'proposed' | 'approved' | 'pushed' | 'failed';
  push_error: string | null;
}

export interface FormItem {
  item_key: string;
  label: string;
  rating: string | null;
  is_na: boolean;
  comment: string | null;
}

export interface FormSection {
  method: string;
  title: string;
  has_ratings: boolean;
  has_comments: boolean;
  ratings_mandatory: boolean;
  comments_mandatory: boolean;
  allow_na: boolean;
  items: FormItem[];
}

/** Someone else's form. When it is anonymous the server leaves the author out entirely. */
export interface FormView {
  id: string;
  form_type: FormType;
  level_order: number;
  status: string;
  is_anonymous: boolean;
  author_employee_id?: string | null;
  author_name?: string | null;
  submitted_at: string | null;
  overall_comment: string | null;
  score: string | null;
  score_hidden: boolean;
  sections: FormSection[];
}

export interface FormSummaryRow {
  form_type: FormType;
  level_order: number;
  score: string | null;
}

export interface AppraisalForm {
  id: string;
  cycle_id: string;
  cycle_name: string;
  employee_id: string;
  employee_name: string;
  form_type: FormType;
  level_order: number;
  status: 'not_started' | 'draft' | 'submitted' | 'pending_approval' | 'returned' | 'approved';
  is_final_level: boolean;
  approval_required: boolean;
  deadline: string | null;
  locked: boolean;
  locked_reason: string | null;
  anonymity_allowed: boolean;
  /** The final reviewer may override the calculated band (the cycle's rating lock is off). */
  may_override_band: boolean;
  band_names: string[];
  final_band: string | null;
  is_anonymous: boolean;
  guideline_document_url: string | null;
  document_url: string | null;
  overall_comment: string | null;
  return_reason: string | null;
  rating_max: string;
  rating_step: string;
  min_comment_length: number;
  score: string | null;
  score_hidden: boolean;
  sections: FormSection[];
  self_appraisal: FormView | null;
  self_appraisal_hidden_reason: string | null;
  multi_rater_inputs: FormView[];
  earlier_levels: FormView[];
  summary: {
    score_hidden: boolean;
    modules: FormSummaryRow[];
    current_score?: string | null;
    current_band?: string | null;
  } | null;
}

export interface EntryIn {
  method: string;
  item_key: string;
  rating: string | null;
  is_na: boolean;
  comment: string | null;
}

export interface FormSave {
  entries: EntryIn[];
  overall_comment: string | null;
  document_url: string | null;
  final_band?: string | null;
}

export interface QueueRow {
  cycle_id: string;
  cycle_name: string;
  employee_id: string;
  employee_name: string;
  form_type: FormType;
  level_order: number;
  deadline: string | null;
  status: string;
  locked: boolean;
  can_choose_raters: boolean;
}

export interface OverdueRow {
  employee_id: string;
  name: string;
  activity: string;
  deadline: string;
  extension_requested: boolean;
}

export interface TeamStripRow {
  employee_id: string;
  name: string;
  self_status: string;
  multi_rater_in: number;
  multi_rater_total: number;
  my_review_status: string;
  final_score: string | null;
  band_name: string | null;
  my_level: number;
}

export interface TeamDashboard {
  cycle_id: string | null;
  cycle_name: string | null;
  cycles: { id: string; name: string; state: CycleState }[];
  team_size: number;
  progress: { self_submitted: number; multi_rater_in: number; reviews_i_owe: number; published: number };
  waiting_on_me: { reviews: number; multi_rater_selections: number; hikes: number; approvals: number };
  overdue: OverdueRow[];
  spread: { band: string; count: number }[];
  strip: TeamStripRow[];
}

export interface Monitor {
  cycle_id: string;
  population: number;
  stages: { key: string; label: string; done: number; of: number }[];
  overdue: OverdueRow[];
}

export interface NormalizationRow {
  band_name: string;
  target_percent: string;
  target_count: number;
  actual_count: number;
}

const base = '/performance/appraisal-cycles';

export async function listCycles(): Promise<CycleListItem[]> {
  const { data } = await apiClient.get<CycleListItem[]>(base);
  return data;
}

export async function createCycle(body: CycleCreate): Promise<Cycle> {
  const { data } = await apiClient.post<Cycle>(base, body);
  return data;
}

export async function getCycle(id: string): Promise<Cycle> {
  const { data } = await apiClient.get<Cycle>(`${base}/${id}`);
  return data;
}

export async function updateCycle(id: string, body: CycleUpdate): Promise<Cycle> {
  const { data } = await apiClient.patch<Cycle>(`${base}/${id}`, body);
  return data;
}

export async function submitCycle(id: string): Promise<Cycle> {
  const { data } = await apiClient.post<Cycle>(`${base}/${id}/submit`);
  return data;
}

export async function startCycle(id: string): Promise<Cycle> {
  const { data } = await apiClient.post<Cycle>(`${base}/${id}/start`);
  return data;
}

export async function publishCycle(id: string): Promise<Cycle> {
  const { data } = await apiClient.post<Cycle>(`${base}/${id}/publish`);
  return data;
}

export async function fetchCriteriaFields(): Promise<CriteriaField[]> {
  const { data } = await apiClient.get<CriteriaField[]>(`${base}/criteria-fields`);
  return data;
}

export async function fetchRoster(id: string): Promise<RosterRow[]> {
  const { data } = await apiClient.get<RosterRow[]>(`${base}/${id}/roster`);
  return data;
}

export async function addToRoster(id: string, employeeId: string): Promise<RosterRow[]> {
  const { data } = await apiClient.post<RosterRow[]>(`${base}/${id}/roster`, { employee_id: employeeId });
  return data;
}

export async function removeFromRoster(id: string, employeeId: string): Promise<RosterRow[]> {
  const { data } = await apiClient.delete<RosterRow[]>(`${base}/${id}/roster/${employeeId}`);
  return data;
}

export async function fetchReviewers(id: string): Promise<ReviewerRow[]> {
  const { data } = await apiClient.get<ReviewerRow[]>(`${base}/${id}/reviewers`);
  return data;
}

export async function reassignReviewer(
  id: string,
  employeeId: string,
  levelOrder: number,
  reviewerEmployeeId: string,
): Promise<ReviewerRow[]> {
  const { data } = await apiClient.put<ReviewerRow[]>(`${base}/${id}/reviewers/${employeeId}`, {
    level_order: levelOrder,
    reviewer_employee_id: reviewerEmployeeId,
  });
  return data;
}

export async function fetchHikeBudget(id: string, percent: string): Promise<HikeBudget> {
  const { data } = await apiClient.post<HikeBudget>(`${base}/${id}/hike-budget`, { percent });
  return data;
}

export async function fetchHikes(id: string): Promise<HikeRow[]> {
  const { data } = await apiClient.get<HikeRow[]>(`${base}/${id}/hikes`);
  return data;
}

export async function proposeHike(id: string, employeeId: string, percent: string): Promise<HikeRow[]> {
  const { data } = await apiClient.put<HikeRow[]>(`${base}/${id}/hikes/${employeeId}`, { hike_percent: percent });
  return data;
}

/** Package 25 (finding 12): the cycle's hike budget against what the hike rows give. */
export interface HikeBudgetStatus {
  budget_set: boolean;
  budget: string | null;
  allocated: string;
  over_by: string;
  currency: string | null;
}

export async function fetchHikeBudgetStatus(id: string): Promise<HikeBudgetStatus> {
  const { data } = await apiClient.get<HikeBudgetStatus>(`${base}/${id}/hikes/budget-status`);
  return data;
}

/** Over the budget the server refuses unless a reason is given (it is audited). */
export async function approveHikes(id: string, overBudgetReason?: string): Promise<HikeRow[]> {
  const { data } = overBudgetReason
    ? await apiClient.post<HikeRow[]>(`${base}/${id}/hikes/approve`, { over_budget_reason: overBudgetReason })
    : await apiClient.post<HikeRow[]>(`${base}/${id}/hikes/approve`);
  return data;
}

export async function fetchMonitor(id: string): Promise<Monitor> {
  const { data } = await apiClient.get<Monitor>(`${base}/${id}/monitor`);
  return data;
}

export async function fetchApprovals(id: string): Promise<FormView[]> {
  const { data } = await apiClient.get<FormView[]>(`${base}/${id}/approvals`);
  return data;
}

export async function approveForm(formId: string): Promise<{ status: string }> {
  const { data } = await apiClient.post<{ status: string }>(`/performance/appraisal-forms/${formId}/approve`);
  return data;
}

export async function returnForm(formId: string, reason: string): Promise<{ status: string }> {
  const { data } = await apiClient.post<{ status: string }>(`/performance/appraisal-forms/${formId}/return`, {
    reason,
  });
  return data;
}

export async function fetchNormalization(id: string): Promise<NormalizationRow[]> {
  const { data } = await apiClient.get<NormalizationRow[]>(`${base}/${id}/normalization`);
  return data;
}

export async function fetchMyReviews(): Promise<QueueRow[]> {
  const { data } = await apiClient.get<QueueRow[]>('/performance/my-reviews');
  return data;
}

const formUrl = (cycleId: string, type: FormType, employeeId: string) =>
  `${base}/${cycleId}/forms/${type}/${employeeId}`;

export async function openForm(cycleId: string, type: FormType, employeeId: string, level: number): Promise<AppraisalForm> {
  const { data } = await apiClient.get<AppraisalForm>(formUrl(cycleId, type, employeeId), { params: { level } });
  return data;
}

export async function saveForm(
  cycleId: string,
  type: FormType,
  employeeId: string,
  level: number,
  body: FormSave,
): Promise<AppraisalForm> {
  const { data } = await apiClient.put<AppraisalForm>(formUrl(cycleId, type, employeeId), body, { params: { level } });
  return data;
}

export async function submitForm(
  cycleId: string,
  type: FormType,
  employeeId: string,
  level: number,
  body: FormSave & { is_anonymous: boolean },
): Promise<AppraisalForm> {
  const { data } = await apiClient.post<AppraisalForm>(`${formUrl(cycleId, type, employeeId)}/submit`, body, {
    params: { level },
  });
  return data;
}

export async function requestExtension(cycleId: string): Promise<{ status: string }> {
  const { data } = await apiClient.post<{ status: string }>(`${base}/${cycleId}/extension-request`);
  return data;
}

export async function fetchTeamDashboard(cycleId?: string): Promise<TeamDashboard> {
  const { data } = await apiClient.get<TeamDashboard>('/performance/team-dashboard', {
    params: cycleId ? { cycle_id: cycleId } : {},
  });
  return data;
}
