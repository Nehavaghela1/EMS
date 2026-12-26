import { apiClient } from '../../../app/api-client';

export interface RunStepState {
  step_key: string;
  completed: boolean;
  completed_by: string | null;
  completed_at: string | null;
  sub_steps: string[] | null;
}

export interface RunStepsResponse {
  run_id: string;
  steps: RunStepState[];
  statutory_components: string[];
}

export interface NetSalaryReviewRow {
  employee_id: string;
  previous_gross: string;
  previous_payable_days: string;
  previous_lop_days: string;
  current_gross: string;
  current_payable_days: string;
  current_lop_days: string;
  percent_change: string;
  reasons: string[];
  period_year: number;
  period_month: number;
}

export interface CompareItemRow {
  name: string;
  kind: 'earning' | 'deduction' | 'contribution';
  previous_amount: string;
  current_amount: string;
  change: string;
  change_percent: string;
}

export async function fetchRunSteps(runId: string): Promise<RunStepsResponse> {
  const { data } = await apiClient.get<RunStepsResponse>(`/payroll/runs/${runId}/steps`);
  return data;
}

export async function completeRunStep(runId: string, stepKey: string): Promise<void> {
  await apiClient.post(`/payroll/runs/${runId}/steps/${stepKey}/complete`);
}

export async function unlockPayrollRun(runId: string, reason: string): Promise<{ status: string }> {
  const { data } = await apiClient.post<{ status: string }>(`/payroll/runs/${runId}/unlock`, {
    reason,
  });
  return data;
}

export async function fetchNetSalaryReview(runId: string): Promise<NetSalaryReviewRow[]> {
  const { data } = await apiClient.get<NetSalaryReviewRow[]>(
    `/payroll/runs/${runId}/net-salary-review`
  );
  return data;
}

export async function fetchEmployeeCompare(
  runId: string,
  employeeId: string
): Promise<CompareItemRow[]> {
  const { data } = await apiClient.get<CompareItemRow[]>(
    `/payroll/runs/${runId}/compare/${employeeId}`
  );
  return data;
}

export async function listLopSummaries(year: number, month: number) {
  const { data } = await apiClient.get(`/payroll/lop-summaries`, { params: { year, month } });
  return data;
}

export async function upsertLopSummary(payload: {
  period_year: number;
  period_month: number;
  employee_id: string;
  // O47: Actual LOP is computed by the server's attendance resolver, never sent.
  lop_adjustment_days: string | null;
  comment: string;
}) {
  const { data } = await apiClient.put(`/payroll/lop-summaries`, payload);
  return data;
}

/** Package 25: give back loss of pay taken in an earlier, finalized month. The server
 * works out the amount at the rate that month paid and pays it in this month's run. */
export async function createLopReversal(payload: {
  period_year: number;
  period_month: number;
  source_period_year: number;
  source_period_month: number;
  employee_id: string;
  reversed_days: string;
  comment: string;
}) {
  const { data } = await apiClient.post(`/payroll/lop-reversals`, payload);
  return data;
}

export async function listBonuses(year?: number, month?: number) {
  const { data } = await apiClient.get(`/payroll/bonuses`, { params: { year, month } });
  return data;
}

export async function applyBonusAction(
  bonusId: string,
  payload: {
    pay_action: string;
    partial_amount?: string;
    partial_percent?: string;
    remainder_action?: string;
    comment?: string;
  }
) {
  const { data } = await apiClient.post(`/payroll/bonuses/${bonusId}/action`, payload);
  return data;
}

export async function listRecoveries() {
  const { data } = await apiClient.get(`/payroll/recoveries`);
  return data;
}


export interface RunLineTotal {
  name: string;
  amount: string;
}

export interface RunPeriodFigures {
  year: number;
  month: number;
  employees: number;
  joiners: number;
  leavers: number;
  calendar_days: number;
  processed: number;
  total: number;
  employee_deposit: string;
  total_deductions: string;
  total_contributions: string;
  total_payroll_cost: string;
  deduction_lines: RunLineTotal[];
  contribution_lines: RunLineTotal[];
}

export interface RunSummary {
  current: RunPeriodFigures;
  previous: RunPeriodFigures | null;
}

/** 8.9 summary band: this run and the previous finalized period (F2). */
export async function fetchRunSummary(runId: string): Promise<RunSummary> {
  const { data } = await apiClient.get<RunSummary>(`/payroll/runs/${runId}/summary`);
  return data;
}

/** 8b F5: Preview Run Payroll works the draft run out again in place (same run id). */
export async function previewPayrollRun(runId: string): Promise<{ id: string; status: string }> {
  const { data } = await apiClient.post<{ id: string; status: string }>(
    `/payroll/runs/${runId}/preview`,
  );
  return data;
}

/** 8b F6: one live row of a sub-step (spec 8.10). Every row names its employee. */
export type StepRecordValue = string | number | boolean | null | string[];
export interface StepRecordRow {
  employee_id: string;
  employee_name: string;
  employee_code: string;
  id?: string;
  [field: string]: StepRecordValue | undefined;
}

export interface StepRecords {
  run_id: string;
  step_key: string;
  /** Keyed by sub-step slug; step 6 is keyed by statutory component. */
  sub_steps: Record<string, StepRecordRow[]>;
}

export async function fetchStepRecords(runId: string, stepKey: string): Promise<StepRecords> {
  const { data } = await apiClient.get<StepRecords>(
    `/payroll/runs/${runId}/steps/${stepKey}/records`,
  );
  return data;
}

/** 8b F7 (P19): one entry of the run's activity rail, newest first. */
export interface RunActivity {
  id: string;
  action: string;
  label: string;
  step_key: string | null;
  actor_name: string;
  at: string;
  /** Refused or aborted: shown in red. */
  alert: boolean;
}

export async function fetchRunActivity(runId: string): Promise<RunActivity[]> {
  const { data } = await apiClient.get<RunActivity[]>(`/payroll/runs/${runId}/activity`);
  return data;
}

export async function recordFinalizeAborted(runId: string): Promise<void> {
  await apiClient.post(`/payroll/runs/${runId}/finalize-aborted`);
}
