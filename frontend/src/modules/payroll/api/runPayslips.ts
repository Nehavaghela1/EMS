import { apiClient } from '../../../app/api-client';

/** Package 9 Part C (P53): the payslips of a finalized run. */

export interface RunPayslipRow {
  employee_id: string;
  payroll_item_id: string;
  employee_code: string;
  name: string;
  department: string | null;
  location: string | null;
  year: number;
  month: number;
  active: boolean;
  released: boolean;
  held: boolean;
  email_sent: boolean;
}

export interface PayslipChannel {
  key: string;
  label: string;
}

export interface PayslipDelivery {
  channel: string;
  sent: number;
  skipped: { employee_id: string; reason: string }[];
}

export interface RunPayslipFilters {
  department_id?: string;
  location_id?: string;
  search?: string;
}

const base = (runId: string) => `/payroll/runs/${runId}/payslips`;

export async function listRunPayslips(runId: string, filters: RunPayslipFilters = {}): Promise<RunPayslipRow[]> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, v]) => v));
  const { data } = await apiClient.get<RunPayslipRow[]>(base(runId), { params });
  return data;
}

export async function listPayslipChannels(runId: string): Promise<PayslipChannel[]> {
  const { data } = await apiClient.get<PayslipChannel[]>(`${base(runId)}/channels`);
  return data;
}

export async function releasePayslips(runId: string, employeeIds: string[]): Promise<{ updated: number }> {
  const { data } = await apiClient.post<{ updated: number }>(`${base(runId)}/release`, { employee_ids: employeeIds });
  return data;
}

export async function holdBackPayslips(runId: string, employeeIds: string[]): Promise<{ updated: number }> {
  const { data } = await apiClient.post<{ updated: number }>(`${base(runId)}/hold`, { employee_ids: employeeIds });
  return data;
}

export async function deliverPayslips(runId: string, channel: string, employeeIds: string[]): Promise<PayslipDelivery> {
  const { data } = await apiClient.post<PayslipDelivery>(`${base(runId)}/deliver`, {
    channel,
    employee_ids: employeeIds,
  });
  return data;
}

/** The chosen payslips as PDFs in one zip. A refusal comes back as the server's message. */
export async function generatePayslips(runId: string, employeeIds: string[]): Promise<void> {
  try {
    const response = await apiClient.post<Blob>(
      `${base(runId)}/generate`,
      { employee_ids: employeeIds },
      { responseType: 'blob' },
    );
    const disposition = String(response.headers?.['content-disposition'] ?? '');
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', match?.[1] ?? 'payslips.zip');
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
