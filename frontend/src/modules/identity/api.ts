import type { LoginResult } from "./mfa";
import { apiClient } from "../../app/api-client";
import type { Page } from "../../shared/api/pagination";

/** Mirrors app/modules/identity/schemas.py::CompanyRegisterRequest exactly
 * (field names read from the generated shared/api/types.gen.ts, not
 * guessed) — `country` is omitted when unset so the backend's own
 * `= "IN"` default applies. */
export interface RegisterCompanyInput {
  company_name: string;
  company_email: string;
  subdomain?: string;
  company_size?: string;
  password?: string;
  industry: string;
  phone: string;
  address: string;
  pan_number: string;
  gst_number?: string;
}

export interface CompanyResponse {
  id: string;
  name: string;
  code: string;
  email: string;
  industry: string | null;
  country: string;
  currency?: string | null;
  status: string;
  /** False once the company is deactivated; sign-in and every request check this. */
  is_active?: boolean;
  subdomain?: string | null;
  company_size?: string | null;
  phone?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  website?: string | null;
  logo_url?: string | null;
  brand_color?: string | null;
  gst_number?: string | null;
  pan_number?: string | null;
  created_at: string;
}

export async function getMyCompany(): Promise<CompanyResponse> {
  const { data } = await apiClient.get<CompanyResponse>("/companies/me");
  return data;
}

export interface UpdateMyCompanyInput {
  name?: string;
  phone?: string | null;
  industry?: string | null;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  pincode?: string | null;
  website?: string | null;
  logo_url?: string | null;
  brand_color?: string | null;
}

export async function updateMyCompany(input: UpdateMyCompanyInput): Promise<CompanyResponse> {
  const { data } = await apiClient.put<CompanyResponse>("/companies/me", input);
  return data;
}

export async function registerCompany(input: RegisterCompanyInput): Promise<CompanyResponse> {
  const { data } = await apiClient.post<CompanyResponse>("/companies/register", input);
  return data;
}

export interface CreateWorkspaceInput {
  company_name: string;
  company_email?: string;
  subdomain?: string;
  country?: string;
  currency?: string;
  timezone?: string;
  date_format?: string;
  seed_departments?: boolean;
  seed_shift?: boolean;
}

export interface UserWorkspaceResponse {
  id: string;
  name: string;
  code: string;
  role: string;
  is_active: boolean;
  logo_url?: string | null;
}

export interface CreateWorkspaceResponse {
  company: CompanyResponse;
  access_token: string;
  token_type: string;
}

export async function createWorkspace(input: CreateWorkspaceInput): Promise<CreateWorkspaceResponse> {
  const { data } = await apiClient.post<CreateWorkspaceResponse>("/companies/workspaces", input);
  return data;
}

export async function getUserWorkspaces(): Promise<UserWorkspaceResponse[]> {
  const { data } = await apiClient.get<UserWorkspaceResponse[]>("/auth/workspaces");
  return data;
}

export async function switchWorkspace(companyId: string): Promise<TokenResponse> {
  const { data } = await apiClient.post<TokenResponse>("/auth/switch-workspace", { company_id: companyId });
  return data;
}

/** GET /industry-presets (WP-14, no route number assigned in Section 10 —
 * see RECONCILIATION.md). Public, names only. */
export async function listIndustryPresets(): Promise<string[]> {
  const { data } = await apiClient.get<string[]>("/industry-presets");
  return data;
}

export interface ActivationPreview {
  first_name: string;
  last_name: string | null;
  company_name: string;
  expires_at: string;
}

export async function previewActivation(token: string): Promise<ActivationPreview> {
  const { data } = await apiClient.get<ActivationPreview>(`/auth/activate/${encodeURIComponent(token)}`);
  return data;
}

export interface ActivateAccountInput {
  token: string;
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

/** Tokens, or (1.11) a set-up step when the company requires two-step sign-in. */
/** Live check while choosing a username at activation (route 9); scoped to the invite's company. */
export async function checkUsernameAvailable(username: string, token: string): Promise<boolean> {
  const { data } = await apiClient.get<{ available: boolean }>(
    `/auth/check-username/${encodeURIComponent(username)}`,
    { params: { token } },
  );
  return data.available;
}

export async function activateAccount(input: ActivateAccountInput): Promise<LoginResult> {
  const { data } = await apiClient.post<LoginResult>("/auth/activate", input);
  return data;
}

export async function forgotPassword(email: string, companyCode?: string): Promise<{ message: string }> {
  const { data } = await apiClient.post<{ message: string }>("/auth/forgot-password", {
    email,
    company_code: companyCode || undefined,
  });
  return data;
}

export interface ResetPasswordInput {
  email: string;
  otp: string;
  new_password: string;
  company_code?: string;
}

export async function resetPassword(input: ResetPasswordInput): Promise<void> {
  await apiClient.post("/auth/reset-password", input);
}

// --- Companies (page 5, super_admin) --------------------------------------

export interface CompanyDetailResponse extends CompanyResponse {
  phone: string | null;
  rejection_reason: string | null;
  approved_at: string | null;
  counts: Record<string, number>;
}

export interface AdminCompanyUpdateInput {
  name?: string;
  phone?: string;
  industry?: string;
  address?: string;
  city?: string;
  state?: string;
  pincode?: string;
  website?: string;
  /** Corrections only the super admin may make. The status is never edited here:
   * approve, reject, deactivate and reactivate are their own actions. */
  country?: string;
  pan_number?: string;
  gst_number?: string;
}

export async function listCompanies(params?: {
  status?: string;
  q?: string;
  page?: number;
  limit?: number;
  sort?: string;
}): Promise<Page<CompanyResponse>> {
  const { data } = await apiClient.get<Page<CompanyResponse>>("/companies", {
    params: {
      status: params?.status && params.status !== "all" ? params.status : undefined,
      q: params?.q || undefined,
      page: params?.page ?? 1,
      limit: params?.limit ?? 15,
      sort: params?.sort || undefined,
    },
  });
  return data;
}

export async function getCompanyDetail(id: string, reveal: boolean = false): Promise<CompanyDetailResponse> {
  const { data } = await apiClient.get<CompanyDetailResponse>(`/companies/${id}`, {
    params: reveal ? { reveal: true } : undefined,
  });
  return data;
}

export async function updateCompanyByAdmin(
  id: string,
  input: AdminCompanyUpdateInput
): Promise<CompanyResponse> {
  const { data } = await apiClient.put<CompanyResponse>(`/companies/${id}`, input);
  return data;
}

export async function listPendingCompanies(page: number, limit: number): Promise<Page<CompanyResponse>> {
  const { data } = await apiClient.get<Page<CompanyResponse>>("/companies", {
    params: { status: "pending", page, limit },
  });
  return data;
}

export interface CompanyApproveResult {
  company: CompanyResponse;
  hr_admin_email: string;
}

export async function approveCompany(id: string): Promise<CompanyApproveResult> {
  const { data } = await apiClient.post<CompanyApproveResult>(`/companies/${id}/approve`);
  return data;
}

export async function rejectCompany(id: string, reason: string): Promise<CompanyResponse> {
  const { data } = await apiClient.post<CompanyResponse>(`/companies/${id}/reject`, { reason });
  return data;
}

/** Super admin closes a company: every signed-in user of it is refused from the next request. */
export async function deactivateCompanyByAdmin(id: string, reason: string): Promise<void> {
  await apiClient.post(`/companies/${id}/deactivate`, { reason });
}

export async function reactivateCompanyByAdmin(id: string): Promise<CompanyResponse> {
  const { data } = await apiClient.post<CompanyResponse>(`/companies/${id}/reactivate`);
  return data;
}

/** The owner closes their own company; the password is asked again. */
export async function deactivateMyCompany(reason: string, password: string): Promise<void> {
  await apiClient.post("/companies/me/deactivate", { reason, password });
}

// --- Settings page (page 27) -----------------------------------------------

export interface ChangePasswordInput {
  current_password: string;
  new_password: string;
}

/** Route 6 — revokes every other signed-in session (Spec 9's own rule).
 * The settings page must tell the user that before they submit. */
export async function changePassword(input: ChangePasswordInput): Promise<void> {
  await apiClient.post("/auth/change-password", input);
}

// --- Locations ---

export interface CompanyLocation {
  id: string;
  company_id: string;
  name: string;
  code: string;
  address_line1?: string;
  city?: string;
  state?: string;
  country: string;
  postal_code?: string;
  is_primary: boolean;
  latitude?: number | null;
  longitude?: number | null;
  geofence_radius_meters?: number | null;
  is_remote_exempt?: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CompanyLocationCreate {
  name: string;
  code: string;
  address_line1?: string;
  city?: string;
  state?: string;
  country?: string;
  postal_code?: string;
  is_primary?: boolean;
  latitude?: number | null;
  longitude?: number | null;
  geofence_radius_meters?: number | null;
  is_remote_exempt?: boolean;
}

export async function listLocations(): Promise<CompanyLocation[]> {
  const { data } = await apiClient.get<CompanyLocation[]>("/companies/locations");
  return data;
}

export async function createLocation(input: CompanyLocationCreate): Promise<CompanyLocation> {
  const { data } = await apiClient.post<CompanyLocation>("/companies/locations", input);
  return data;
}

export async function updateLocation(id: string, input: Partial<CompanyLocationCreate>): Promise<CompanyLocation> {
  const { data } = await apiClient.put<CompanyLocation>(`/companies/locations/${id}`, input);
  return data;
}

export async function deactivateLocation(id: string): Promise<void> {
  await apiClient.delete(`/companies/locations/${id}`);
}

export async function reactivateLocation(id: string): Promise<void> {
  await apiClient.post(`/companies/locations/${id}/reactivate`);
}

export async function setHeadOffice(id: string): Promise<CompanyLocation> {
  const { data } = await apiClient.post<CompanyLocation>(`/companies/locations/${id}/set-head-office`);
  return data;
}

// ── Admin Delegation ────────────────────────────────────────────────────────

export interface AdminUser {
  id: string;
  email: string;
  role: "owner" | "hr_admin" | "employee" | "manager" | "super_admin";
  first_name: string | null;
  last_name: string | null;
  employee_id: string | null;
  position: string | null;   // Designation / job title
  hire_date: string | null;  // ISO date — shown as "Member since" in the table
}

/** GET /users/administrators — returns all owner/hr_admin users in the tenant. */
export async function listAdministrators(): Promise<AdminUser[]> {
  const { data } = await apiClient.get<AdminUser[]>("/users/administrators");
  return data;
}

/** PATCH /users/{id}/role — promotes or revokes a user's admin role.
 *  Only callable by the workspace owner. */
export async function updateUserRole(
  userId: string,
  role: "hr_admin" | "employee"
): Promise<{ message: string }> {
  const { data } = await apiClient.patch<{ message: string }>(`/users/${userId}/role`, { role });
  return data;
}

// ── Roles and permissions (Spec 10.2a, phase 1 package 1.9) ─────────────────

export type PermissionLevel = "none" | "view" | "operate" | "configure";
export type PermissionScope = "own" | "team" | "department" | "location" | "company";
export type CompanyRole = "owner" | "hr_admin" | "manager" | "employee";

export interface PermissionCell {
  role: CompanyRole;
  level: PermissionLevel;
  scope: PermissionScope;
  default_level: PermissionLevel;
  default_scope: PermissionScope;
  is_custom: boolean;
  editable: boolean;
}

export interface PermissionRow {
  key: string;
  area: string;
  description: string;
  cells: PermissionCell[];
}

export interface PermissionMatrix {
  roles: CompanyRole[];
  scopes: PermissionScope[];
  can_edit: boolean;
  rows: PermissionRow[];
}

export interface PermissionChange {
  key: string;
  role: CompanyRole;
  level: PermissionLevel;
  scope: PermissionScope;
}

export async function getPermissionMatrix(): Promise<PermissionMatrix> {
  const { data } = await apiClient.get<PermissionMatrix>("/companies/me/permissions");
  return data;
}

export async function updatePermissionMatrix(changes: PermissionChange[]): Promise<PermissionMatrix> {
  const { data } = await apiClient.put<PermissionMatrix>("/companies/me/permissions", { changes });
  return data;
}

// ── Settings registry (Spec 10.2b, phase 2) ─────────────────────────────────

export type SettingValue = string | number | boolean | number[] | string[];

export interface CompanySetting {
  key: string;
  section: string;
  label: string;
  description: string;
  type: "decimal" | "integer" | "boolean" | "text" | "choice" | "choices" | "timezone" | "weekdays" | "date";
  choices: string[];
  minimum: string | null;
  maximum: string | null;
  value: SettingValue;
  default: SettingValue;
  is_overridden: boolean;
  is_default?: boolean;
  overridable?: boolean;
  override_count?: number;
  editable: boolean;
}

export interface SettingOverride {
  id?: string;
  key?: string;
  scope_type: "employee" | "employment_type" | "department" | "location" | "group";
  scope_value: string;
  value: SettingValue;
  note?: string | null;
}

export async function getCompanySettings(): Promise<CompanySetting[]> {
  const { data } = await apiClient.get<{ settings: CompanySetting[] }>("/companies/me/settings");
  return data.settings;
}

/** `null` puts a setting back to its default. */
export async function updateCompanySettings(
  values: Record<string, SettingValue | null>,
): Promise<CompanySetting[]> {
  const { data } = await apiClient.put<{ settings: CompanySetting[] }>("/companies/me/settings", { values });
  return data.settings;
}

export async function resetCompanySetting(key: string): Promise<CompanySetting[]> {
  const { data } = await apiClient.delete<{ settings: CompanySetting[] }>(
    `/companies/me/settings/${encodeURIComponent(key)}`,
  );
  return data.settings;
}

export async function getSettingOverrides(key: string): Promise<SettingOverride[]> {
  const { data } = await apiClient.get<{ key: string; overrides: SettingOverride[] }>(
    `/companies/me/settings/${encodeURIComponent(key)}/overrides`,
  );
  return data.overrides;
}

export async function setSettingOverrides(
  key: string,
  overrides: SettingOverride[],
): Promise<SettingOverride[]> {
  const { data } = await apiClient.put<{ key: string; overrides: SettingOverride[] }>(
    `/companies/me/settings/${encodeURIComponent(key)}/overrides`,
    { overrides },
  );
  return data.overrides;
}
