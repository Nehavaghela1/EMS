import { apiClient } from '../../../app/api-client';

/** Package 9 Part A (P49): the outcome of a finalized run. Every figure is the server's
 * (Rule 13); the page only shows it. */

export interface OutcomePayables {
  bank_transfer: string;
  bank_transfer_employees: number;
  left_out_employees: number;
  left_out_amount: string;
  total: string;
}

export interface OutcomeTax {
  amount: string;
  employees: number;
}

export interface OutcomeContribution {
  component: string;
  employee_share: string;
  employer_share: string;
  other_charges: string;
  total: string;
  employees: number;
}

export interface RunOutcome {
  run_id: string;
  year: number;
  month: number;
  payables: OutcomePayables;
  tax: OutcomeTax | null;
  contributions: OutcomeContribution[];
}

export interface ContributionSummaryRow {
  employee_id: string;
  employee_code: string;
  name: string;
  employee_share: string;
  employer_share: string;
  other_charges: string;
  total: string;
}

export interface ContributionSummary {
  component: string;
  employee_share: string;
  employer_share: string;
  other_charges: string;
  total: string;
  rows: ContributionSummaryRow[];
}

export async function fetchRunOutcome(runId: string): Promise<RunOutcome> {
  const { data } = await apiClient.get<RunOutcome>(`/payroll/runs/${runId}/outcome`);
  return data;
}

export async function fetchContributionSummary(
  runId: string,
  component: string,
): Promise<ContributionSummary> {
  const { data } = await apiClient.get<ContributionSummary>(
    `/payroll/runs/${runId}/outcome/${encodeURIComponent(component)}`,
  );
  return data;
}

/** P54: download the run's pay register (Excel). A refusal comes back as the server's message. */
export async function downloadPayRegister(runId: string): Promise<void> {
  try {
    const response = await apiClient.get<Blob>(`/payroll/runs/${runId}/register`, {
      responseType: 'blob',
    });
    const disposition = String(response.headers?.['content-disposition'] ?? '');
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', match?.[1] ?? 'pay-register.xlsx');
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  } catch (err) {
    const resp = (err as { response?: { data?: unknown } }).response;
    if (resp && resp.data instanceof Blob) {
      try {
        resp.data = JSON.parse(await resp.data.text());
      } catch {
        // keep the original error
      }
    }
    throw err;
  }
}
