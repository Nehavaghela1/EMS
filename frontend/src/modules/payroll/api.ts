import { apiClient } from "../../app/api-client";
import type { Page } from "../../shared/api/pagination";

export type ComponentType = "earning" | "deduction";
export type CalculationType = "fixed" | "percentage" | "balance";
export type PercentageOf = "ctc" | "basic";

export interface SalaryComponentInput {
  code: string;
  name: string;
  type: ComponentType;
  calculation_type: CalculationType;
  value?: string | null;
  percentage_of?: PercentageOf | null;
  is_taxable?: boolean;
  is_statutory?: boolean;
  display_order?: number;
  /** WP40: the component's own payroll settings. */
  in_pf_wage?: boolean;
  /** WP45 / package 25 (finding 6): counts toward PF only while the PF wage is under the
   * ceiling. Never together with in_pf_wage; earnings only (the server refuses both). */
  pf_below_ceiling_only?: boolean;
  in_esi_wage?: boolean;
  is_prorated?: boolean;
  rounding?: ComponentRounding;
  hide_when_zero?: boolean;
  payslip_name?: string | null;
}

/** WP40: to the cent, to the nearest whole unit, or up to the next whole unit. */
export type ComponentRounding = "cent" | "unit_nearest" | "unit_up";

/** WP40: who a structure is meant for; empty lists mean anyone. */
export interface StructureScope {
  location_ids?: string[];
  department_ids?: string[];
  group_ids?: string[];
  /** Only people in the scope may be given this structure. */
  restrict_to_scope?: boolean;
}

export interface SalaryComponent extends SalaryComponentInput {
  id: string;
  structure_id: string;
  value: string | null;
  percentage_of: PercentageOf | null;
  is_taxable: boolean;
  is_statutory: boolean;
  display_order: number;
}

export interface SalaryStructureListItem {
  id: string;
  name: string;
  country: string;
  level: string | null;
  is_active: boolean;
  /** The row's edition. Sent back on save so a stale page cannot overwrite a
   * newer edit; see SalaryStructureUpdateInput.version. */
  version: number;
  component_count: number;
  location_ids?: string[];
  department_ids?: string[];
  group_ids?: string[];
  restrict_to_scope?: boolean;
  created_at: string;
  updated_at: string;
  created_by_email: string | null;
  updated_by_email: string | null;
}

export interface SalaryStructure {
  id: string;
  name: string;
  country: string;
  level: string | null;
  is_active: boolean;
  version: number;
  components: SalaryComponent[];
  location_ids?: string[];
  department_ids?: string[];
  group_ids?: string[];
  restrict_to_scope?: boolean;
  created_at: string;
  updated_at: string;
  created_by_email: string | null;
  updated_by_email: string | null;
}

export interface SalaryStructureCreateInput extends StructureScope {
  name: string;
  country?: string;
  level?: string | null;
  components: SalaryComponentInput[];
}

/** WP40: a structure on an employee's salary screen; the fitting ones come first. */
export interface StructureSuggestion {
  id: string;
  name: string;
  level: string | null;
  restrict_to_scope: boolean;
  fits: boolean;
  matched_on: string[];
}

export interface SalaryAssignInput {
  structure_id: string;
  ctc: string;
  effective_from: string;
  revision_reason?: string | null;
  hourly_rate?: string | null;
}

export interface EmployeeSalaryResponse {
  id: string;
  employee_id: string;
  structure_id: string;
  ctc: string;
  hourly_rate?: string | null;
  effective_from: string;
  created_at: string;
}

export interface StatutoryConfig {
  pf_enabled: boolean;
  pf_employee_rate: string;
  pf_employer_rate: string;
  pf_wage_ceiling: string;
  pf_restrict_to_ceiling: boolean;
  /** WP45 / package 25 (finding 6): the employer's PF inside the CTC (the country's default
   * when unset), the employer's EDLI inside the CTC, and a ceiling cut for unpaid days. */
  pf_employer_in_ctc?: boolean;
  pf_edli_in_ctc?: boolean;
  pf_prorate_ceiling?: boolean;
  esi_enabled: boolean;
  esi_employee_rate: string;
  esi_employer_rate: string;
  esi_wage_ceiling: string;
  pt_enabled: boolean;
  pt_state: string;
  /** WP40: one company state, or each employee's work-location state. */
  pt_state_source?: "company" | "work_location";
  /** WP40: states the company confirms charge no professional tax. */
  pt_exempt_states?: string[];
  lwf_enabled: boolean;
  lwf_employee_amount: string;
  lwf_months: number[];
  tds_enabled: boolean;
  default_tax_regime: string;
  payout_bank_name?: string | null;
  payout_account_number?: string | null;
  payout_ifsc_code?: string | null;
  payout_enabled?: boolean;
  /** WP27: the company's country and the statutory schemes it has; nothing else is offered. */
  country?: string;
  currency?: string | null;
  offered_schemes?: string[];
  /** WP32: the country's own schemes a company switches on here (the UAE's GPSSA), with
   * their display names, and the country's name. All sent by the server. */
  scheme_switches?: Record<string, boolean>;
  scheme_labels?: Record<string, string>;
  country_name?: string | null;
  /** WP44: the employer's registration numbers (which exist depends on the country) and
   * the person who deducts tax. */
  tan_number?: string | null;
  pf_establishment_code?: string | null;
  esi_employer_code?: string | null;
  tds_circle?: string | null;
  deductor_name?: string | null;
  deductor_designation?: string | null;
  employer_id_fields?: StatutoryIdField[];
}

/** WP44: one statutory number, named and checked by the country's rules. */
export interface StatutoryIdField {
  key: string;
  label: string;
  hint: string;
  value: string | null;
}

export interface PtSlab {
  id: string;
  state: string;
  income_min: string;
  income_max: string | null;
  monthly_amount: string;
  special_month: number | null;
  special_month_amount: string | null;
  source_note: string | null;
}

export interface TaxSlab {
  id: string;
  country: string;
  financial_year: string;
  regime: string;
  min_income: string;
  max_income: string | null;
  rate_percent: string;
  cess_percent: string;
  surcharge_rules: Record<string, unknown> | null;
  source_note: string | null;
}

export interface PayrollRun {
  id: string;
  company_id: string;
  month: number;
  year: number;
  status: string;
  run_type: string;
  idempotency_key: string;
  total_employees: number | null;
  total_gross: string | null;
  total_deductions: string | null;
  total_net: string | null;
  total_employer_cost: string | null;
  approved_by: string | null;
  approved_at: string | null;
  /** WP40: the day the run pays, from the pay-day settings. */
  pay_date?: string | null;
  error_message?: string | null;
  is_attendance_unlocked?: boolean;
  attendance_unlocked_at?: string | null;
  attendance_unlocked_by?: string | null;
  attendance_unlock_reason?: string | null;
  created_at: string;
}

export interface PayrollItemLine {
  code: string;
  name: string;
  amount: string;
  project_id?: string;
  project_name?: string;
  hours?: string;
  rate?: string;
  is_fallback?: boolean;
}

export interface PayrollItem {
  id: string;
  payroll_run_id: string;
  month?: number | null;
  year?: number | null;
  employee_id: string;
  ctc_snapshot: string;
  gross_salary: string;
  total_deductions: string;
  net_salary: string;
  employer_cost: string;
  earnings_json: PayrollItemLine[];
  deductions_json: PayrollItemLine[];
  employer_contributions_json: PayrollItemLine[];
  working_days: string;
  present_days: string;
  absent_days: string;
  half_days: string;
  paid_leave_days: string;
  lop_days: string;
  reimbursement_amount: string;
  payout_account_number?: string | null;
  /** WP34: the currency the amounts are in, and the net pay in words, both from the server. */
  currency?: string | null;
  net_pay_in_words?: string | null;
  /** Package 19 (S58): the template this payslip was issued with; it never changes. */
  issued_template?: IssuedTemplate | null;
  created_at?: string;
  updated_at?: string;
}

export interface IssuedTemplate {
  name: string | null;
  version: number | null;
  layout: string;
  issued_at: string | null;
}

export interface PayrollRunDetail {
  run: PayrollRun;
  items: PayrollItem[];
}

export type ReimbursementType = "travel" | "food" | "medical" | "telephone" | "other";
export type ReimbursementStatus = "pending" | "approved" | "rejected" | "paid" | "withdrawn";

export interface Reimbursement {
  id: string;
  employee_id: string;
  type: ReimbursementType;
  amount: string;
  expense_date: string;
  description: string;
  file_object_id: string | null;
  status: ReimbursementStatus;
  approved_by: string | null;
  approved_at: string | null;
  rejection_reason: string | null;
  added_to_payroll_run_id: string | null;
  created_at: string;
}

export interface ReimbursementCreateInput {
  type: ReimbursementType;
  amount: string;
  expense_date: string;
  description: string;
  file_object_id?: string | null;
}

export interface ReimbursementReviewInput {
  action: "approve" | "reject";
  rejection_reason?: string | null;
}

// API Functions

export async function listStructures(page = 1, limit = 20, company_id?: string): Promise<Page<SalaryStructureListItem>> {
  const res = await apiClient.get<Page<SalaryStructureListItem>>("/payroll/structures", {
    params: { page, limit, company_id: company_id || undefined },
  });
  return res.data;
}

export async function createStructure(data: SalaryStructureCreateInput): Promise<SalaryStructure> {
  const res = await apiClient.post<SalaryStructure>("/payroll/structures", data);
  return res.data;
}

export interface SalaryStructureUpdateInput extends StructureScope {
  name?: string;
  level?: string | null;
  is_active?: boolean;
  components?: SalaryComponentInput[];
  /** The edition this edit started from. The API refuses the save with a 409
   * if the structure has been changed by someone else since. */
  version?: number;
}

/** PUT /payroll/structures/{id} — components are replaced whole, never patched. */
export async function updateStructure(
  id: string,
  data: SalaryStructureUpdateInput
): Promise<SalaryStructure> {
  const res = await apiClient.put<SalaryStructure>(`/payroll/structures/${id}`, data);
  return res.data;
}

/** DELETE /payroll/structures/{id} — the server refuses (409) while employees use it. */
export async function deleteStructure(id: string): Promise<void> {
  await apiClient.delete(`/payroll/structures/${id}`);
}

export async function getStructure(id: string): Promise<SalaryStructure> {
  const res = await apiClient.get<SalaryStructure>(`/payroll/structures/${id}`);
  return res.data;
}

/** GET /payroll/structures/for-employee/{id}: the structures to offer for this employee. */
export async function suggestStructures(employeeId: string): Promise<StructureSuggestion[]> {
  const res = await apiClient.get<StructureSuggestion[]>(
    `/payroll/structures/for-employee/${employeeId}`
  );
  return res.data;
}

export async function assignEmployeeSalary(
  employeeId: string,
  data: SalaryAssignInput
): Promise<EmployeeSalaryResponse> {
  const res = await apiClient.post<EmployeeSalaryResponse>(
    `/payroll/employees/${employeeId}/assign`,
    data
  );
  return res.data;
}

// 2. Statutory Config & Slabs
/** WP45 / package 25 (finding 6): one employee's own PF settings. A null wage rule follows
 * the company's "restrict to ceiling". */
export interface EmployeePfSettings {
  employee_id: string;
  pf_exempt: boolean;
  pf_wage_rule: "actual" | "restricted" | null;
}

export async function getEmployeePfSettings(employeeId: string): Promise<EmployeePfSettings> {
  const res = await apiClient.get<EmployeePfSettings>(`/payroll/employees/${employeeId}/pf-settings`);
  return res.data;
}

export async function updateEmployeePfSettings(
  employeeId: string,
  body: { pf_exempt: boolean; pf_wage_rule: "actual" | "restricted" | null },
): Promise<EmployeePfSettings> {
  const res = await apiClient.put<EmployeePfSettings>(`/payroll/employees/${employeeId}/pf-settings`, body);
  return res.data;
}

export async function getStatutoryConfig(): Promise<StatutoryConfig> {
  const res = await apiClient.get<StatutoryConfig>("/payroll/statutory-config");
  return res.data;
}

export async function updateStatutoryConfig(
  data: Partial<StatutoryConfig>
): Promise<StatutoryConfig> {
  const res = await apiClient.put<StatutoryConfig>("/payroll/statutory-config", data);
  return res.data;
}

/** The PT slabs recorded for the company's states (the server picks them). */
export async function listPtSlabs(): Promise<PtSlab[]> {
  const res = await apiClient.get<PtSlab[]>("/payroll/pt-slabs");
  return res.data;
}

export async function listTaxSlabs(
  country: string,
  financial_year: string,
  regime?: string,
): Promise<TaxSlab[]> {
  const res = await apiClient.get<TaxSlab[]>("/payroll/tax-slabs", {
    params: { country, financial_year, regime },
  });
  return res.data;
}

// ── Global Statutory Rates & Compliance (Platform Super Admin API) ─────────────
export interface StatutoryRate {
  id: string;
  country: string;
  scheme: "epf" | "esi";
  employee_rate: string;
  employer_rate: string;
  wage_ceiling: string;
  employer_epf_rate: string | null;
  employer_eps_rate: string | null;
  edli_rate: string | null;
  admin_charge_rate: string | null;
  employee_exempt_daily_wage: string | null;
  effective_from: string;
  effective_to: string | null;
  source_url: string;
  source_title: string;
  source_note: string | null;
  verified_on: string;
  created_at?: string;
}

export interface StatutoryRateCreateInput {
  country: string;
  scheme: string;
  employee_rate: number | string;
  employer_rate: number | string;
  wage_ceiling: number | string;
  employer_epf_rate?: number | string | null;
  employer_eps_rate?: number | string | null;
  edli_rate?: number | string | null;
  admin_charge_rate?: number | string | null;
  employee_exempt_daily_wage?: number | string | null;
  effective_from: string;
  source_url: string;
  source_title: string;
  verified_on: string;
  source_note?: string | null;
}

export async function listStatutoryRates(params?: {
  country?: string;
  scheme?: string;
  on_date?: string;
  page?: number;
  limit?: number;
}): Promise<Page<StatutoryRate>> {
  const res = await apiClient.get<Page<StatutoryRate>>("/payroll/statutory-rates", {
    params: {
      country: params?.country || undefined,
      scheme: params?.scheme || undefined,
      on_date: params?.on_date || undefined,
      page: params?.page ?? 1,
      limit: params?.limit ?? 50,
    },
  });
  return res.data;
}

export async function createStatutoryRate(data: StatutoryRateCreateInput): Promise<StatutoryRate> {
  const res = await apiClient.post<StatutoryRate>("/payroll/statutory-rates", data);
  return res.data;
}

export async function deleteStatutoryRate(rateId: string): Promise<void> {
  await apiClient.delete(`/payroll/statutory-rates/${rateId}`);
}

export interface RegionStateItem {
  code: string;
  name: string;
  states: string[];
  currency?: string;
  timezone?: string;
  date_format?: string;
}

export async function listSupportedRegions(): Promise<RegionStateItem[]> {
  const res = await apiClient.get<RegionStateItem[]>("/regions");
  return res.data;
}

// 3. Payroll Runs
export async function createPayrollRun(
  month: number,
  year: number,
  run_type = "regular",
  employee_ids?: string[]
): Promise<PayrollRun> {
  // Generate random client-side Idempotency-Key
  const idempotencyKey = `run-${Date.now()}-${Math.random().toString(36).substring(2, 9)}`;
  const res = await apiClient.post<PayrollRun>(
    "/payroll/runs",
    { month, year, run_type, employee_ids },
    { headers: { "Idempotency-Key": idempotencyKey } }
  );
  return res.data;
}

export async function listPayrollRuns(status?: string, page = 1, limit = 20): Promise<Page<PayrollRun>> {
  const res = await apiClient.get<Page<PayrollRun>>("/payroll/runs", {
    params: { status_filter: status, page, limit },
  });
  return res.data;
}

export async function getPayrollRunDetail(id: string): Promise<PayrollRunDetail> {
  const res = await apiClient.get<PayrollRunDetail>(`/payroll/runs/${id}`);
  return res.data;
}

/** GET /payroll/runs/{id}/payment-file — the bank advice for an approved run.
 * A refusal (409 for a run that is not approved) comes back as a Blob; it is read
 * back into JSON so parseApiError can show the server's own message. */
export async function downloadPaymentFile(runId: string): Promise<void> {
  try {
    const response = await apiClient.get<Blob>(`/payroll/runs/${runId}/payment-file`, {
      params: { format: "csv" },
      responseType: "blob",
    });
    const disposition = String(response.headers?.["content-disposition"] ?? "");
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", match?.[1] ?? `bank_advice_${runId}.csv`);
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

/** Opens a claim's receipt. The API serves it as an attachment, so the blob is
 * saved under the file name the server sends. */
export async function downloadReimbursementReceipt(claimId: string): Promise<void> {
  try {
    const response = await apiClient.get<Blob>(`/payroll/reimbursements/${claimId}/receipt`, {
      responseType: "blob",
    });
    const disposition = String(response.headers?.["content-disposition"] ?? "");
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = window.URL.createObjectURL(response.data);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", match?.[1] ?? `receipt_${claimId}`);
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

export async function approvePayrollRun(id: string): Promise<PayrollRun> {
  const res = await apiClient.post<PayrollRun>(`/payroll/runs/${id}/approve`);
  return res.data;
}

export async function deletePayrollRun(id: string): Promise<void> {
  await apiClient.delete(`/payroll/runs/${id}`);
}

export async function unlockPayrollRunAttendance(
  id: string,
  reason: string
): Promise<PayrollRun> {
  const res = await apiClient.post<PayrollRun>(`/payroll/runs/${id}/unlock-attendance`, {
    unlocked: true,
    reason,
  });
  return res.data;
}

export async function relockPayrollRunAttendance(
  id: string,
  reason: string
): Promise<PayrollRun> {
  const res = await apiClient.post<PayrollRun>(`/payroll/runs/${id}/lock-attendance`, {
    unlocked: false,
    reason,
  });
  return res.data;
}

export interface SendPayslipsRecipientResult {
  employee_id: string;
  status: "queued" | "skipped";
  reason: string | null;
}

export interface SendPayslipsResponse {
  run_id: string;
  delivery: "console" | "queued";
  total_selected: number;
  queued_count: number;
  skipped_count: number;
  recipients: SendPayslipsRecipientResult[];
}

export async function sendPayrollRunPayslips(
  id: string,
  employeeIds: string[] = []
): Promise<SendPayslipsResponse> {
  const res = await apiClient.post<SendPayslipsResponse>(`/payroll/runs/${id}/send-payslips`, {
    employee_ids: employeeIds,
  });
  return res.data;
}



// 4. Payslips & Reimbursements
export async function listMyPayslips(): Promise<PayrollItem[]> {
  const res = await apiClient.get<PayrollItem[] | { items: PayrollItem[] }>("/payroll/payslips/me");
  if (Array.isArray(res.data)) {
    return res.data;
  }
  return (res.data as { items?: PayrollItem[] })?.items || [];
}

export async function listEmployeePayslips(employeeId: string): Promise<PayrollItem[]> {
  const res = await apiClient.get<PayrollItem[] | { items: PayrollItem[] }>(`/payroll/payslips/${employeeId}`);
  if (Array.isArray(res.data)) {
    return res.data;
  }
  return (res.data as { items?: PayrollItem[] })?.items || [];
}

export async function submitReimbursement(
  data: ReimbursementCreateInput
): Promise<Reimbursement> {
  const res = await apiClient.post<Reimbursement>("/payroll/reimbursements", data);
  return res.data;
}

export async function listReimbursements(
  status?: ReimbursementStatus,
  page = 1,
  limit = 20
): Promise<Page<Reimbursement>> {
  const res = await apiClient.get<Page<Reimbursement>>("/payroll/reimbursements", {
    params: { status, page, limit },
  });
  return res.data;
}

/** POST /payroll/reimbursements/{id}/withdraw — the claimant withdraws a pending claim. */
export async function withdrawReimbursement(id: string): Promise<Reimbursement> {
  const res = await apiClient.post<Reimbursement>(`/payroll/reimbursements/${id}/withdraw`);
  return res.data;
}

export async function reviewReimbursement(
  id: string,
  data: ReimbursementReviewInput
): Promise<Reimbursement> {
  const res = await apiClient.put<Reimbursement>(`/payroll/reimbursements/${id}`, data);
  return res.data;
}

export interface SalaryHistoryItem {
  id: string;
  structure_id: string;
  structure_name: string;
  ctc: string;
  effective_from: string;
  effective_to?: string | null;
  revision_reason?: string | null;
  created_at: string;
}

export async function getEmployeeSalaryHistory(
  employeeId: string,
  params?: { page?: number; limit?: number; from_date?: string; to_date?: string }
): Promise<Page<SalaryHistoryItem>> {
  const res = await apiClient.get<Page<SalaryHistoryItem>>(`/payroll/employees/${employeeId}/salary-history`, {
    params,
  });
  return res.data;
}

export interface BankAccountRequest {
  account_holder: string;
  bank_name: string;
  account_number: string;
  /** The branch code where the country uses one (India: IFSC); null where an IBAN serves. */
  ifsc_code: string | null;
}

export interface BankAccountResponse {
  employee_id: string;
  account_holder: string;
  bank_name: string;
  account_number: string;
  ifsc_code: string | null;
  updated_at: string;
}

export async function getMyBankAccount(): Promise<BankAccountResponse> {
  const res = await apiClient.get<BankAccountResponse>("/payroll/bank-account/me");
  return res.data;
}

/** POST to the reveal endpoint. The returned account_number is the full decrypted value.
 * Never cache the result — the caller must drop it from state on Hide. */
export async function revealMyBankAccount(): Promise<BankAccountResponse> {
  const res = await apiClient.post<BankAccountResponse>("/payroll/bank-account/me/reveal");
  return res.data;
}

export async function saveMyBankAccount(data: BankAccountRequest): Promise<BankAccountResponse> {
  const res = await apiClient.put<BankAccountResponse>("/payroll/bank-account/me", data);
  return res.data;
}

export async function getEmployeeBankAccount(employeeId: string): Promise<BankAccountResponse> {
  const res = await apiClient.get<BankAccountResponse>(`/payroll/employees/${employeeId}/bank-account`);
  return res.data;
}

/** POST to the reveal endpoint for a specific employee (hr_admin / owner only).
 * The returned account_number is the full decrypted value.
 * Never cache the result — the caller must drop it from state on Hide. */
export async function revealEmployeeBankAccount(employeeId: string): Promise<BankAccountResponse> {
  const res = await apiClient.post<BankAccountResponse>(`/payroll/employees/${employeeId}/bank-account/reveal`);
  return res.data;
}

export async function saveEmployeeBankAccount(
  employeeId: string,
  data: BankAccountRequest
): Promise<BankAccountResponse> {
  const res = await apiClient.put<BankAccountResponse>(`/payroll/employees/${employeeId}/bank-account`, data);
  return res.data;
}

export interface PayrollPaymentRecord {
  id: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  amount: string;
  status: string;
  bank_reference?: string | null;
  paid_on?: string | null;
}

export async function getPayrollRunPayments(runId: string): Promise<PayrollPaymentRecord[]> {
  const res = await apiClient.get<PayrollPaymentRecord[]>(`/payroll/runs/${runId}/payments`);
  return res.data;
}

// --- Tax Worksheet, Annual Earnings & Salary Certificate ---

export interface TaxWorksheetColumnItem {
  code: string;
  name: string;
  actual: string;
  projection: string;
  total: string;
}

export interface TaxWorksheetSlabRow {
  slab_range: string;
  rate_percent: string;
  taxable_amount: string;
  tax_amount: string;
}

export interface TaxWorksheetResponse {
  status: "available" | "no_payroll";
  message?: string | null;
  month: number;
  year: number;
  financial_year: string;
  regime: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  designation?: string | null;
  pan_number?: string | null;
  pan_warning?: string | null;
  gross_earnings: TaxWorksheetColumnItem[];
  total_gross: TaxWorksheetColumnItem;
  allowances_exempt: TaxWorksheetColumnItem;
  previous_employment_taxable_income: TaxWorksheetColumnItem;
  standard_deduction: TaxWorksheetColumnItem;
  section_deductions: TaxWorksheetColumnItem[];
  income_chargeable_salaries: TaxWorksheetColumnItem;
  other_income: TaxWorksheetColumnItem;
  chapter_via_deductions_qualifying: TaxWorksheetColumnItem;
  chapter_via_deductions_deductible: TaxWorksheetColumnItem;
  total_taxable_income: string;
  slab_breakdowns: TaxWorksheetSlabRow[];
  gross_tax_liability: string;
  rebate_87a: string;
  marginal_relief: string;
  tax_after_rebate: string;
  surcharge: string;
  health_education_cess: string;
  total_tax_payable: string;
  tds_till_last_month: string;
  tds_this_month: string;
  tds_previous_employer: string;
  total_tds_paid: string;
  tax_payable_or_refundable: string;
  remaining_months_count: number;
  monthly_tds_remaining: string;
}

export async function getMyTaxWorksheet(month: number, year: number): Promise<TaxWorksheetResponse> {
  const res = await apiClient.get<TaxWorksheetResponse>("/payroll/tax-worksheet/me", {
    params: { month, year },
  });
  return res.data;
}

export async function getEmployeeTaxWorksheet(
  employeeId: string,
  month: number,
  year: number
): Promise<TaxWorksheetResponse> {
  const res = await apiClient.get<TaxWorksheetResponse>(`/payroll/tax-worksheet/${employeeId}`, {
    params: { month, year },
  });
  return res.data;
}

export interface AnnualEarningsMonthInfo {
  month: number;
  year: number;
  label: string;
  has_payroll: boolean;
  net_salary?: string | null;
}

export interface AnnualEarningsRowItem {
  group: "earnings" | "reimbursements" | "statutories" | "donations" | "taxes" | "deductions" | "net_pay";
  code: string;
  name: string;
  monthly_amounts: (string | null)[];
  total_ytd: string;
}

export interface AnnualEarningsResponse {
  financial_year: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  months: AnnualEarningsMonthInfo[];
  rows: AnnualEarningsRowItem[];
}

export async function getMyAnnualEarnings(financialYear: string): Promise<AnnualEarningsResponse> {
  const res = await apiClient.get<AnnualEarningsResponse>("/payroll/annual-earnings/me", {
    params: { financial_year: financialYear },
  });
  return res.data;
}

export async function getEmployeeAnnualEarnings(
  employeeId: string,
  financialYear: string
): Promise<AnnualEarningsResponse> {
  const res = await apiClient.get<AnnualEarningsResponse>(`/payroll/annual-earnings/${employeeId}`, {
    params: { financial_year: financialYear },
  });
  return res.data;
}

export async function exportMyAnnualEarnings(financialYear: string): Promise<Blob> {
  const res = await apiClient.get("/payroll/annual-earnings/me/export", {
    params: { financial_year: financialYear },
    responseType: "blob",
  });
  return res.data;
}

export interface SalaryCertificateComponent {
  code: string;
  name: string;
  type: string;
  monthly_amount: string;
  annual_amount: string;
}

export interface SalaryCertificateResponse {
  company_name: string;
  company_registered_address: string;
  company_logo_url?: string | null;
  employee_id: string;
  employee_code: string;
  employee_name: string;
  designation?: string | null;
  date_of_joining: string;
  residential_address?: string | null;
  annual_ctc: string;
  monthly_gross: string;
  components: SalaryCertificateComponent[];
  signatory_name: string;
  signatory_title: string;
  issued_date: string;
}

export async function getMySalaryCertificate(): Promise<SalaryCertificateResponse> {
  const res = await apiClient.get<SalaryCertificateResponse>("/payroll/salary-certificate/me");
  return res.data;
}

export async function getEmployeeSalaryCertificate(employeeId: string): Promise<SalaryCertificateResponse> {
  const res = await apiClient.get<SalaryCertificateResponse>(`/payroll/salary-certificate/${employeeId}`);
  return res.data;
}

/** A PDF reply as a File named by the server (Content-Disposition), so a download
 * keeps the server's file name; without that header the plain Blob comes back. */
function namedPdf(res: { data: Blob; headers?: Record<string, unknown> }): Blob {
  const header = String(res.headers?.["content-disposition"] ?? "");
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(header);
  if (!match || typeof File === "undefined") return res.data;
  return new File([res.data], decodeURIComponent(match[1]), { type: res.data.type || "application/pdf" });
}

export async function downloadMyPayslipPdf(payrollItemId: string): Promise<Blob> {
  const res = await apiClient.get<Blob>(`/payroll/payslips/me/${payrollItemId}/pdf`, {
    responseType: "blob",
  });
  return namedPdf(res);
}

export async function downloadMyTaxWorksheetPdf(month: number, year: number): Promise<Blob> {
  const res = await apiClient.get<Blob>("/payroll/tax-worksheet/me/pdf", {
    params: { month, year },
    responseType: "blob",
  });
  return namedPdf(res);
}

export async function downloadMySalaryCertificatePdf(): Promise<Blob> {
  const res = await apiClient.get<Blob>("/payroll/salary-certificate/me/pdf", {
    responseType: "blob",
  });
  return namedPdf(res);
}


// --- Payroll inputs (phase 8) -------------------------------------------------

export interface ReadinessCheck {
  key: string;
  label: string;
  severity: "block" | "warn" | "off";
  count: number;
  items: { employee_id: string | null; employee_name: string | null; detail: string }[];
}

export interface PayrollReadiness {
  month: number;
  year: number;
  ready: boolean;
  checks: ReadinessCheck[];
}

export async function getPayrollReadiness(month: number, year: number): Promise<PayrollReadiness> {
  const { data } = await apiClient.get<PayrollReadiness>("/payroll/runs/readiness", { params: { month, year } });
  return data;
}

/** Package 5: one finding of the run gate's validation log. */
export interface PayrollValidation {
  id: string;
  period_year: number;
  period_month: number;
  run_type: "regular" | "off_cycle";
  run_id: string | null;
  severity: "error" | "warning";
  code: string;
  message: string;
  employee_id: string | null;
  entity_type: string | null;
  entity_id: string | null;
  is_overridable: boolean;
  overridden_by: string | null;
  overridden_at: string | null;
  override_reason: string | null;
}

export interface PayrollValidationLog {
  month: number;
  year: number;
  run_type: "regular" | "off_cycle";
  /** Server-decided: no error is open (each fixed or overridden). */
  can_run: boolean;
  findings: PayrollValidation[];
}

export async function getPayrollValidationLog(month: number, year: number): Promise<PayrollValidationLog> {
  const { data } = await apiClient.get<PayrollValidationLog>("/payroll/runs/validations", { params: { month, year } });
  return data;
}

export async function refreshPayrollValidationLog(month: number, year: number): Promise<PayrollValidationLog> {
  const { data } = await apiClient.post<PayrollValidationLog>("/payroll/runs/validations/refresh", null, {
    params: { month, year },
  });
  return data;
}

export async function overridePayrollValidation(id: string, reason: string): Promise<PayrollValidation> {
  const { data } = await apiClient.post<PayrollValidation>(`/payroll/runs/validations/${id}/override`, { reason });
  return data;
}

export interface PayrollAdjustment {
  id: string;
  employee_id: string;
  month: string;
  kind: "earning" | "deduction";
  category: string;
  label: string;
  amount: string;
  taxable: boolean;
  status: "pending" | "included" | "dismissed";
  payroll_run_id: string | null;
  days: string | null;
  // 8.7 / 8.8: lines the system worked out (lop_correction or overtime)
  auto_source?: string | null;
  lop_delta?: string | null;
  amount_overridden?: boolean;
}

export interface AdjustmentInput {
  employee_id: string;
  month: number;
  year: number;
  kind: "earning" | "deduction";
  category: "bonus" | "arrears" | "other_earning" | "recovery" | "other_deduction";
  label: string;
  amount: string;
  taxable: boolean;
}

export async function listAdjustments(month: number, year: number): Promise<PayrollAdjustment[]> {
  const { data } = await apiClient.get<PayrollAdjustment[]>("/payroll/adjustments", { params: { month, year } });
  return data;
}

export async function addAdjustment(input: AdjustmentInput): Promise<PayrollAdjustment> {
  const { data } = await apiClient.post<PayrollAdjustment>("/payroll/adjustments", input);
  return data;
}

export async function removeAdjustment(id: string): Promise<void> {
  await apiClient.delete(`/payroll/adjustments/${id}`);
}

export interface SalaryHold {
  id: string;
  employee_id: string;
  month: string;
  reason: string;
  released_at: string | null;
}

export async function listHolds(month: number, year: number): Promise<SalaryHold[]> {
  const { data } = await apiClient.get<SalaryHold[]>("/payroll/holds", { params: { month, year } });
  return data;
}

export async function holdSalary(input: { employee_id: string; month: number; year: number; reason: string }): Promise<SalaryHold> {
  const { data } = await apiClient.post<SalaryHold>("/payroll/holds", input);
  return data;
}

export async function releaseHold(id: string): Promise<SalaryHold> {
  const { data } = await apiClient.post<SalaryHold>(`/payroll/holds/${id}/release`);
  return data;
}

export interface StatutoryOverride {
  employee_id: string;
  pf_enabled: boolean | null;
  esi_enabled: boolean | null;
  pt_enabled: boolean | null;
  tax_regime: "old" | "new" | null;
  note: string | null;
}

export async function listStatutoryOverrides(): Promise<StatutoryOverride[]> {
  const { data } = await apiClient.get<StatutoryOverride[]>("/payroll/statutory-overrides");
  return data;
}

export async function setStatutoryOverride(employeeId: string, input: Omit<StatutoryOverride, "employee_id">): Promise<StatutoryOverride> {
  const { data } = await apiClient.put<StatutoryOverride>(`/payroll/statutory-overrides/${employeeId}`, input);
  return data;
}

export async function clearStatutoryOverride(employeeId: string): Promise<void> {
  await apiClient.delete(`/payroll/statutory-overrides/${employeeId}`);
}

// --- Automatic lines and overtime policies (8.7 / 8.8) -------------------------

export async function workOutAutoLines(month: number, year: number): Promise<PayrollAdjustment[]> {
  const { data } = await apiClient.post<PayrollAdjustment[]>("/payroll/adjustments/work-out", { month, year });
  return data;
}

export async function overwriteAdjustment(id: string, amount: string): Promise<PayrollAdjustment> {
  const { data } = await apiClient.put<PayrollAdjustment>(`/payroll/adjustments/${id}`, { amount });
  return data;
}

export type WageBase = "basic" | "basic_da" | "basic_da_retaining" | "gross";

export interface OvertimePolicy {
  id: string;
  name: string;
  multiplier: string;
  wage_base: WageBase;
  group_id: string | null;
  priority: number;
  is_active: boolean;
}

export type OvertimePolicyInput = Omit<OvertimePolicy, "id">;

export async function listOvertimePolicies(): Promise<OvertimePolicy[]> {
  const { data } = await apiClient.get<OvertimePolicy[]>("/payroll/overtime-policies");
  return data;
}

export async function createOvertimePolicy(input: OvertimePolicyInput): Promise<OvertimePolicy> {
  const { data } = await apiClient.post<OvertimePolicy>("/payroll/overtime-policies", input);
  return data;
}

export async function updateOvertimePolicy(id: string, input: OvertimePolicyInput): Promise<OvertimePolicy> {
  const { data } = await apiClient.put<OvertimePolicy>(`/payroll/overtime-policies/${id}`, input);
  return data;
}

export async function deleteOvertimePolicy(id: string): Promise<void> {
  await apiClient.delete(`/payroll/overtime-policies/${id}`);
}

// --- Raises (phase 9, package 9.1/9.2) ---

export type RaiseStatus = "pending" | "approved" | "rejected" | "cancelled";

/** `current_ctc` / `proposed_ctc` are present only for someone who may see salaries. */
export interface RaiseProposal {
  id: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  summary_id: string | null;
  increment_percent: string;
  current_ctc: string | null;
  proposed_ctc: string | null;
  effective_from: string;
  reason: string;
  status: RaiseStatus;
  proposed_by: string;
  created_at: string;
  decided_at: string | null;
  salary_id: string | null;
}

export interface RaiseProposalInput {
  employee_id: string;
  effective_from: string;
  reason: string;
  /** Exact decimal text, e.g. "7.50"; or `proposed_ctc` instead; or neither with `summary_id`. */
  increment_percent?: string;
  proposed_ctc?: string;
  summary_id?: string;
}

export async function listRaises(status?: RaiseStatus): Promise<RaiseProposal[]> {
  const { data } = await apiClient.get<RaiseProposal[]>("/payroll/raises", { params: status ? { status } : {} });
  return data;
}

export async function proposeRaise(input: RaiseProposalInput): Promise<RaiseProposal> {
  const { data } = await apiClient.post<RaiseProposal>("/payroll/raises", input);
  return data;
}

export async function cancelRaise(id: string): Promise<RaiseProposal> {
  const { data } = await apiClient.post<RaiseProposal>(`/payroll/raises/${id}/cancel`);
  return data;
}

// ── Payslip and letter templates (Settings → Payroll) ────────────────────────────

/** Every option a template can carry. A kind only accepts the keys its
 * `default_options` lists; the server refuses any other with 422. */
export type DocumentOptions = Record<string, string | number | boolean | string[] | null>;

export interface DocumentField {
  name: string;
  description: string;
  sample: string;
}

export interface DocumentLayout {
  layout: string;
  label: string;
  description: string;
  is_default: boolean;
  is_custom: boolean;
  options: DocumentOptions;
  updated_at: string | null;
  /** Package 19: the company's name for it (the label when never named), and its version. */
  name?: string;
  version?: number;
}

export interface DocumentKind {
  kind: string;
  label: string;
  group: "payslip" | "letter";
  description: string;
  default_layout: string;
  /** Letters only: whether employees may download it themselves (portal setting). */
  employee_download: boolean | null;
  /** Letters only: whether the letter is switched on at all; null for payslips. */
  enabled?: boolean | null;
  fields: DocumentField[];
  default_options: DocumentOptions;
  layouts: DocumentLayout[];
}

/** A refusal that came back as a Blob is read back into JSON so parseApiError can
 * show the server's own message. */
async function blobErrorToJson(err: unknown): Promise<never> {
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

async function getPdf(url: string, data?: DocumentOptions): Promise<Blob> {
  try {
    const res = data
      ? await apiClient.post<Blob>(url, data, { responseType: "blob" })
      : await apiClient.get<Blob>(url, { responseType: "blob" });
    return res.data;
  } catch (err) {
    return blobErrorToJson(err);
  }
}

export async function listDocumentTemplates(): Promise<DocumentKind[]> {
  const res = await apiClient.get<DocumentKind[]>("/payroll/document-templates");
  return res.data;
}

export async function getDocumentTemplate(kind: string): Promise<DocumentKind> {
  const res = await apiClient.get<DocumentKind>(`/payroll/document-templates/${kind}`);
  return res.data;
}

export async function saveDocumentTemplate(
  kind: string,
  layout: string,
  options: DocumentOptions,
): Promise<DocumentKind> {
  const res = await apiClient.put<DocumentKind>(`/payroll/document-templates/${kind}/${layout}`, options);
  return res.data;
}

export async function setDocumentEnabled(kind: string, enabled: boolean): Promise<DocumentKind> {
  const res = await apiClient.post<DocumentKind>(`/payroll/document-templates/${kind}/enabled`, { enabled });
  return res.data;
}

export async function setDefaultDocumentTemplate(kind: string, layout: string): Promise<DocumentKind> {
  const res = await apiClient.post<DocumentKind>(`/payroll/document-templates/${kind}/${layout}/default`);
  return res.data;
}

export async function resetDocumentTemplate(kind: string, layout: string): Promise<DocumentKind> {
  const res = await apiClient.delete<DocumentKind>(`/payroll/document-templates/${kind}/${layout}`);
  return res.data;
}

/** The PDF this layout prints with the saved options plus `options` (unsaved), for a
 * made-up employee. Saves nothing. */
export async function previewDocumentTemplate(
  kind: string,
  layout: string,
  options: DocumentOptions,
): Promise<Blob> {
  return getPdf(`/payroll/document-templates/${kind}/${layout}/preview`, options);
}

export interface PreviewLine {
  name: string;
  amount: string;
  ytd: string | null;
}

export interface PreviewPair {
  label: string;
  value: string;
}

/** The live preview's content: every figure formatted by the server (Rule 13). */
export interface PayslipPreview {
  kind: string;
  layout: string;
  options: DocumentOptions;
  blocks: string[];
  has_logo: boolean;
  company_name: string;
  address_lines: string[];
  title: string;
  details: PreviewPair[];
  days_line: string | null;
  show_ytd: boolean;
  earnings: PreviewLine[];
  deductions: PreviewLine[];
  gross_total: string;
  deductions_total: string;
  gross_ytd: string | null;
  deductions_ytd: string | null;
  net_label: string;
  net_pay: string;
  net_words: string | null;
  net_formula: string;
  reimbursements: string | null;
  employer_contributions: PreviewLine[];
  summary_rows: PreviewPair[];
  components: { code: string; name: string; type: "earning" | "deduction"; shown: boolean }[];
}

/** The payslip this template draws with the saved options plus `options` (unsaved). */
export async function getPayslipPreviewData(
  kind: string,
  layout: string,
  options: DocumentOptions,
): Promise<PayslipPreview> {
  const res = await apiClient.post<PayslipPreview>(
    `/payroll/document-templates/${kind}/${layout}/preview-data`,
    options,
  );
  return res.data;
}

// ── Payroll letters and the employee portal ──────────────────────────────────────

export interface PayrollPortal {
  banner_message: string | null;
  contact_name: string | null;
  contact_email: string | null;
  /** Which letters employees may download: salary_certificate, revision_letter, bonus_letter. */
  documents: string[];
}

export interface SalaryRevisionItem {
  id: string;
  ctc: string;
  effective_from: string;
  previous_ctc: string | null;
  revision_reason: string | null;
}

export interface BonusLetterItem {
  id: string;
  label: string;
  amount: string;
  month: string;
  status: string;
}

export async function getPayrollPortal(): Promise<PayrollPortal> {
  const res = await apiClient.get<PayrollPortal>("/payroll/letters/portal");
  return res.data;
}

export async function listMyRevisions(): Promise<SalaryRevisionItem[]> {
  const res = await apiClient.get<SalaryRevisionItem[]>("/payroll/letters/me/revisions");
  return res.data;
}

export async function listMyBonuses(): Promise<BonusLetterItem[]> {
  const res = await apiClient.get<BonusLetterItem[]>("/payroll/letters/me/bonuses");
  return res.data;
}

export async function downloadMyRevisionLetter(salaryId: string): Promise<Blob> {
  return getPdf(`/payroll/letters/me/revisions/${salaryId}/pdf`);
}

export async function downloadMyBonusLetter(adjustmentId: string): Promise<Blob> {
  return getPdf(`/payroll/letters/me/bonuses/${adjustmentId}/pdf`);
}

export async function listEmployeeRevisions(employeeId: string): Promise<SalaryRevisionItem[]> {
  const res = await apiClient.get<SalaryRevisionItem[]>(`/payroll/letters/employees/${employeeId}/revisions`);
  return res.data;
}

export async function listEmployeeBonuses(employeeId: string): Promise<BonusLetterItem[]> {
  const res = await apiClient.get<BonusLetterItem[]>(`/payroll/letters/employees/${employeeId}/bonuses`);
  return res.data;
}

export async function downloadEmployeeRevisionLetter(employeeId: string, salaryId: string): Promise<Blob> {
  return getPdf(`/payroll/letters/employees/${employeeId}/revisions/${salaryId}/pdf`);
}

export async function downloadEmployeeBonusLetter(employeeId: string, adjustmentId: string): Promise<Blob> {
  return getPdf(`/payroll/letters/employees/${employeeId}/bonuses/${adjustmentId}/pdf`);
}

export async function downloadFinalSettlementStatement(employeeId: string): Promise<Blob> {
  return getPdf(`/payroll/letters/employees/${employeeId}/final-settlement/pdf`);
}

// ── WP44: an employee's statutory numbers ───────────────────────────────────────

export interface EmployeeStatutoryIds {
  employee_id: string;
  fields: StatutoryIdField[];
}

export async function getMyStatutoryIds(): Promise<EmployeeStatutoryIds> {
  const res = await apiClient.get<EmployeeStatutoryIds>("/payroll/statutory-ids/me");
  return res.data;
}

export async function getEmployeeStatutoryIds(employeeId: string): Promise<EmployeeStatutoryIds> {
  const res = await apiClient.get<EmployeeStatutoryIds>(`/payroll/statutory-ids/${employeeId}`);
  return res.data;
}

/** Only the numbers sent change; null clears one. */
export async function updateEmployeeStatutoryIds(
  employeeId: string,
  values: Record<string, string | null>,
): Promise<EmployeeStatutoryIds> {
  const res = await apiClient.put<EmployeeStatutoryIds>(`/payroll/statutory-ids/${employeeId}`, values);
  return res.data;
}
