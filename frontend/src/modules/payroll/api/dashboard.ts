import { apiClient } from '../../../app/api-client';

/** Package 9 Part E (L22): the payroll dashboard. Every figure, chart series included, is
 * computed by the server (Rule 13); the page only draws it. */

export interface DashboardCost {
  gross: string;
  employer_contributions: string;
  total: string;
}

export interface DashboardPeriod {
  run_id: string;
  year: number;
  month: number;
  period_start: string;
  period_end: string;
  status: string;
  steps_done: number;
  steps_total: number;
  employees_in_run: number;
  processed: number;
  eligible: number;
  cost: DashboardCost;
}

export interface DashboardWaiting {
  key: string;
  label: string;
  count: number;
  link: string;
}

export interface DashboardTrendPoint {
  run_id: string;
  year: number;
  month: number;
  total_cost: string;
  headcount: number;
  cost_per_head: string;
}

export interface DashboardSlice {
  id: string | null;
  name: string;
  total_cost: string;
  headcount: number;
}

export interface DashboardComponent {
  component: string;
  amount: string;
  employees: number;
  due_date: string | null;
  overdue: boolean;
}

export interface DashboardPerson {
  employee_id: string;
  employee_code: string;
  name: string;
  on: string;
}

export interface PayrollDashboard {
  period: DashboardPeriod | null;
  waiting: DashboardWaiting[];
  trend: DashboardTrendPoint[];
  by_department: DashboardSlice[];
  by_location: DashboardSlice[];
  split: { earnings: string; deductions: string; contributions: string } | null;
  statutory: DashboardComponent[];
  joiners: DashboardPerson[];
  leavers: DashboardPerson[];
}

export interface DashboardRow {
  employee_id: string;
  employee_code: string;
  name: string;
  department: string | null;
  location: string | null;
  gross: string;
  employer_contributions: string;
  total_cost: string;
}

export interface DashboardFilters {
  run_id?: string;
  department_id?: string;
  location_id?: string;
}

const clean = (f: DashboardFilters) => Object.fromEntries(Object.entries(f).filter(([, v]) => v));

export async function fetchPayrollDashboard(filters: DashboardFilters = {}): Promise<PayrollDashboard> {
  const { data } = await apiClient.get<PayrollDashboard>('/payroll/dashboard', { params: clean(filters) });
  return data;
}

export async function fetchDashboardRows(filters: DashboardFilters & { run_id: string }): Promise<DashboardRow[]> {
  const { data } = await apiClient.get<DashboardRow[]>('/payroll/dashboard/rows', { params: clean(filters) });
  return data;
}
