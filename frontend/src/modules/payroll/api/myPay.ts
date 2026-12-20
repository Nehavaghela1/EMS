import { apiClient } from '../../../app/api-client';

/** Package 9 Part F: the employee's own payroll. Every figure is the server's (Rule 13). */

export interface UnreleasedMonth {
  year: number;
  month: number;
}

export interface MyPayLine {
  name: string;
  kind: 'earning' | 'deduction' | 'contribution';
  previous_amount: string;
  current_amount: string;
  change: string;
}

export interface MyPayExplained {
  payroll_item_id: string;
  year: number;
  month: number;
  gross: string;
  total_deductions: string;
  net: string;
  lop_days: string;
  previous_year: number | null;
  previous_month: number | null;
  previous_net: string | null;
  previous_lop_days: string | null;
  net_change: string | null;
  lines: MyPayLine[];
  reasons: string[];
}

export interface MyStructureLine {
  code: string;
  name: string;
  type: string;
  annual_amount: string | null;
  monthly_amount: string | null;
  note: string;
}

export interface MySalaryStructure {
  structure_name: string;
  annual_ctc: string;
  effective_from: string;
  lines: MyStructureLine[];
}

export interface MyRecovery {
  kind: string;
  total_amount: string;
  instalment_amount: string;
  recovered_to_date: string;
  outstanding: string;
  floor_adjusted: boolean;
  instalments: { year: number; month: number; amount: string; reduced_by_net_pay_floor: boolean }[];
}

const ME = '/payroll/payslips/me';

export async function fetchUnreleasedMonths(): Promise<UnreleasedMonth[]> {
  const { data } = await apiClient.get<UnreleasedMonth[]>(`${ME}/unreleased`);
  return data;
}

export async function fetchMyPayExplained(itemId: string): Promise<MyPayExplained> {
  const { data } = await apiClient.get<MyPayExplained>(`${ME}/${itemId}/explain`);
  return data;
}

export async function fetchMySalaryStructure(): Promise<MySalaryStructure> {
  const { data } = await apiClient.get<MySalaryStructure>(`${ME}/structure`);
  return data;
}

export async function fetchMyRecoveries(): Promise<MyRecovery[]> {
  const { data } = await apiClient.get<MyRecovery[]>(`${ME}/recoveries`);
  return data;
}
