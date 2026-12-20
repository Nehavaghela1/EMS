import { apiClient } from '../../../app/api-client';

/** Package 9 Part B (P50-P52): payment batches of a finalized run. Every figure here is
 * computed by the server (Rule 13); the page only shows it. */

export interface PendingLine {
  employee_id: string;
  employee_code: string;
  name: string;
  amount: string;
}

export interface PendingPayments {
  amount: string;
  employees: number;
  lines: PendingLine[];
}

export interface PaymentBatch {
  id: string;
  payroll_run_id: string;
  name: string;
  description: string | null;
  account_bank_name: string | null;
  account_last4: string | null;
  account_ifsc: string | null;
  status: 'not_paid' | 'paid';
  total_amount: string;
  employee_count: number;
  marked_paid_at: string | null;
  created_at: string;
}

export interface PaymentInstruction {
  bank_name: string;
  amount: string;
  employees: number;
}

export interface PaymentBatchEmployee {
  employee_id: string;
  employee_code: string;
  name: string;
  bank_name: string | null;
  account_last4: string | null;
  ifsc_code: string | null;
  amount: string;
}

export interface PaymentBatchDetail extends PaymentBatch {
  instructions: PaymentInstruction[];
  employees: PaymentBatchEmployee[];
}

export interface PaymentBatchInput {
  name: string;
  description?: string | null;
  /** Leave out to batch every pending salary at once. */
  employee_ids?: string[];
}

const base = (runId: string) => `/payroll/runs/${runId}/batches`;

export async function fetchPendingPayments(runId: string): Promise<PendingPayments> {
  const { data } = await apiClient.get<PendingPayments>(`${base(runId)}/pending`);
  return data;
}

export async function listPaymentBatches(runId: string): Promise<PaymentBatch[]> {
  const { data } = await apiClient.get<PaymentBatch[]>(base(runId));
  return data;
}

export async function fetchPaymentBatch(runId: string, batchId: string): Promise<PaymentBatchDetail> {
  const { data } = await apiClient.get<PaymentBatchDetail>(`${base(runId)}/${batchId}`);
  return data;
}

export async function createPaymentBatch(runId: string, input: PaymentBatchInput): Promise<PaymentBatch> {
  const { data } = await apiClient.post<PaymentBatch>(base(runId), input);
  return data;
}

export async function updatePaymentBatch(
  runId: string,
  batchId: string,
  input: { name?: string; description?: string | null },
): Promise<PaymentBatch> {
  const { data } = await apiClient.patch<PaymentBatch>(`${base(runId)}/${batchId}`, input);
  return data;
}

export async function deletePaymentBatch(runId: string, batchId: string): Promise<void> {
  await apiClient.delete(`${base(runId)}/${batchId}`);
}

export async function markPaymentBatchPaid(runId: string, batchId: string): Promise<PaymentBatch> {
  const { data } = await apiClient.post<PaymentBatch>(`${base(runId)}/${batchId}/mark-paid`);
  return data;
}

/** Download a batch statement as Excel or PDF; a refusal comes back as the server's message. */
export async function downloadBatchStatement(
  runId: string,
  batchId: string,
  format: 'xlsx' | 'pdf',
): Promise<void> {
  try {
    const response = await apiClient.get<Blob>(`${base(runId)}/${batchId}/statement`, {
      params: { format },
      responseType: 'blob',
    });
    const disposition = String(response.headers?.['content-disposition'] ?? '');
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', match?.[1] ?? `payment-batch.${format}`);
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
