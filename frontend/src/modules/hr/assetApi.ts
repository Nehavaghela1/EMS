import { apiClient } from "../../app/api-client";

export interface AssetAssignmentItem {
  id: string;
  company_id: string;
  asset_id: string;
  employee_id: string;
  assigned_on: string;
  assigned_by: string | null;
  returned_on: string | null;
  condition_out: string;
  condition_in: string | null;
  outcome: string | null;
  recovery_amount: string | null;
  waived: boolean;
  waived_by: string | null;
  waived_reason: string | null;
  fnf_override_amount: string | null;
  fnf_override_by: string | null;
  fnf_override_reason: string | null;
  notes: string | null;
  created_at: string;
  asset_code?: string | null;
  asset_name?: string | null;
  asset_category?: string | null;
  effective_recovery_amount: string;
}

export interface AssetItem {
  id: string;
  company_id: string;
  asset_code: string;
  name: string;
  category: string;
  purchase_date: string | null;
  purchase_amount: string | null;
  warranty_expiry: string | null;
  condition: string;
  status: string;
  location_id: string | null;
  notes: string | null;
  created_at: string;
  open_assignment: AssetAssignmentItem | null;
}

export async function listAssets(params?: {
  q?: string;
  category?: string;
  status?: string;
}): Promise<AssetItem[]> {
  const { data } = await apiClient.get<AssetItem[]>("/assets", { params });
  return data;
}

export async function createAsset(payload: {
  asset_code: string;
  name: string;
  category: string;
  condition?: string;
  purchase_amount?: string | null;
  notes?: string | null;
}): Promise<AssetItem> {
  const { data } = await apiClient.post<AssetItem>("/assets", payload);
  return data;
}

export async function issueAsset(
  assetId: string,
  payload: { employee_id: string; condition_out?: string; notes?: string }
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/assets/${assetId}/issue`,
    payload
  );
  return data;
}

export async function returnAsset(
  assignmentId: string,
  payload: {
    outcome: "returned" | "lost" | "damaged";
    condition_in?: string;
    recovery_amount?: string | null;
    notes?: string;
  }
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/assets/assignments/${assignmentId}/return`,
    payload
  );
  return data;
}

export async function waiveAsset(
  assignmentId: string,
  reason: string
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/assets/assignments/${assignmentId}/waive`,
    { reason }
  );
  return data;
}

export async function overrideAssetFnf(
  assignmentId: string,
  recovery_amount: string,
  reason: string
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/assets/assignments/${assignmentId}/fnf-override`,
    { recovery_amount, reason }
  );
  return data;
}

export async function listEmployeeAssets(
  employeeId: string,
  openOnly = false
): Promise<AssetAssignmentItem[]> {
  const { data } = await apiClient.get<AssetAssignmentItem[]>(
    `/assets/employees/${employeeId}`,
    { params: { open_only: openOnly } }
  );
  return data;
}

// --- Package 6: categories, depreciation, returns and damage ------------------------

export interface AssetValuation {
  purchase_amount: string | null;
  current_value: string | null;
  depreciation_rate_percent: string | null;
  /** Package 25 (finding 9): straight line to nothing over this many months. */
  useful_life_months?: number | null;
  rate_set: boolean;
  months_elapsed: number | null;
}

export interface AssetCategory {
  id: string;
  name: string;
  code: string;
  depreciation_rate_percent: string | null;
  useful_life_months: number | null;
  is_active: boolean;
  asset_count: number;
}

export interface AssetHead {
  employee_id: string;
  name: string;
  department_name: string;
}

export interface AssetPhoto {
  id: string;
  stage: "submission" | "approval" | "rejection" | "damage";
  file_url: string;
  uploaded_at: string;
}

export type DefectLevel = "minor" | "moderate" | "major" | "beyond_repair";

export interface AssetDamage {
  id: string;
  return_id: string;
  defect_level: DefectLevel;
  detail: string;
  assessed_value: string;
  proposed_recovery: string;
  final_recovery: string | null;
  override_by: string | null;
  override_reason: string | null;
  recovery_mode: "salary_deduction" | "fnf" | "waived" | null;
  decided_by: string | null;
  decided_at: string | null;
  payroll_adjustment_id: string | null;
}

export interface AssetReturn {
  id: string;
  assignment_id: string;
  submitted_by: string;
  submitted_by_name: string;
  submitted_to_head: string;
  submitted_at: string;
  condition_note: string | null;
  status: "submitted" | "approved" | "rejected";
  responded_by: string | null;
  responded_at: string | null;
  response_reason: string | null;
  asset_id: string | null;
  asset_code: string | null;
  asset_name: string | null;
  photos: AssetPhoto[];
  damage: AssetDamage | null;
}

export interface AssetHandler {
  employee_id: string;
  name: string;
  assigned_on: string;
  returned_on: string | null;
}

export interface AssetDamageCase {
  damage: AssetDamage;
  ret: AssetReturn;
  asset_id: string;
  asset_code: string;
  asset_name: string;
  employee_id: string;
  employee_name: string;
  leaving: boolean;
  valuation: AssetValuation;
  handlers: AssetHandler[];
}

export interface AssetWithValue extends AssetItem {
  category_id: string | null;
  category_name: string | null;
  valuation: AssetValuation | null;
}

export async function listAssetsWithValue(params?: {
  q?: string;
  category?: string;
  status?: string;
}): Promise<AssetWithValue[]> {
  const { data } = await apiClient.get<AssetWithValue[]>("/assets", { params });
  return data;
}

export async function createAssetInCategory(payload: {
  asset_code: string;
  name: string;
  category_id: string;
  purchase_date?: string | null;
  purchase_amount?: string | null;
}): Promise<AssetWithValue> {
  const { data } = await apiClient.post<AssetWithValue>("/assets", payload);
  return data;
}

export async function listAssetCategories(): Promise<AssetCategory[]> {
  const { data } = await apiClient.get<AssetCategory[]>("/assets/categories");
  return data;
}

export interface AssetCategoryInput {
  name: string;
  code: string;
  depreciation_rate_percent: string | null;
  useful_life_months: number | null;
  is_active: boolean;
}

export async function createAssetCategory(payload: AssetCategoryInput): Promise<AssetCategory> {
  const { data } = await apiClient.post<AssetCategory>("/assets/categories", payload);
  return data;
}

export async function updateAssetCategory(
  id: string,
  payload: AssetCategoryInput
): Promise<AssetCategory> {
  const { data } = await apiClient.put<AssetCategory>(`/assets/categories/${id}`, payload);
  return data;
}

export async function listAssetHeads(): Promise<AssetHead[]> {
  const { data } = await apiClient.get<AssetHead[]>("/assets/heads");
  return data;
}

export async function listMyAssets(): Promise<AssetAssignmentItem[]> {
  const { data } = await apiClient.get<AssetAssignmentItem[]>("/assets/my");
  return data;
}

export async function listMyAssetReturns(): Promise<AssetReturn[]> {
  const { data } = await apiClient.get<AssetReturn[]>("/assets/my/returns");
  return data;
}

export async function submitAssetReturn(
  assignmentId: string,
  payload: { head_id: string; condition_note?: string; photos?: File[] }
): Promise<AssetReturn> {
  const form = new FormData();
  form.append("head_id", payload.head_id);
  if (payload.condition_note) form.append("condition_note", payload.condition_note);
  for (const p of payload.photos ?? []) form.append("photos", p);
  const { data } = await apiClient.post<AssetReturn>(
    `/assets/assignments/${assignmentId}/submit-return`,
    form
  );
  return data;
}

export async function listAssetReturnInbox(
  status: "submitted" | "approved" | "rejected" = "submitted"
): Promise<AssetReturn[]> {
  const { data } = await apiClient.get<AssetReturn[]>("/assets/returns/inbox", {
    params: { status },
  });
  return data;
}

export async function respondToAssetReturn(
  returnId: string,
  payload: {
    decision: "approve" | "reject";
    reason?: string;
    defect_level?: DefectLevel;
    damage_detail?: string;
    photos?: File[];
    damage_photos?: File[];
  }
): Promise<AssetReturn> {
  const form = new FormData();
  form.append("decision", payload.decision);
  if (payload.reason) form.append("reason", payload.reason);
  if (payload.defect_level) form.append("defect_level", payload.defect_level);
  if (payload.damage_detail) form.append("damage_detail", payload.damage_detail);
  for (const p of payload.photos ?? []) form.append("photos", p);
  for (const p of payload.damage_photos ?? []) form.append("damage_photos", p);
  const { data } = await apiClient.post<AssetReturn>(`/assets/returns/${returnId}/respond`, form);
  return data;
}

export async function listAssetDamages(openOnly = true): Promise<AssetDamageCase[]> {
  const { data } = await apiClient.get<AssetDamageCase[]>("/assets/damages", {
    params: { open_only: openOnly },
  });
  return data;
}

export async function chargeAssetDamage(
  damageId: string,
  payload: { amount?: string; reason?: string; recovery_mode: "salary_deduction" | "fnf" }
): Promise<AssetDamageCase> {
  const { data } = await apiClient.post<AssetDamageCase>(
    `/assets/damages/${damageId}/charge`,
    payload
  );
  return data;
}

export async function waiveAssetDamage(damageId: string, reason: string): Promise<AssetDamageCase> {
  const { data } = await apiClient.post<AssetDamageCase>(`/assets/damages/${damageId}/waive`, {
    reason,
  });
  return data;
}

export async function listSuppressedChecklistItems(departmentId: string): Promise<string[]> {
  const { data } = await apiClient.get<string[]>("/assets/checklist-items/suppressions", {
    params: { department_id: departmentId },
  });
  return data;
}

export async function suppressChecklistItem(itemId: string, departmentId: string): Promise<void> {
  await apiClient.post(`/assets/checklist-items/${itemId}/suppress`, null, {
    params: { department_id: departmentId },
  });
}

export async function unsuppressChecklistItem(itemId: string, departmentId: string): Promise<void> {
  await apiClient.delete(`/assets/checklist-items/${itemId}/suppress`, {
    params: { department_id: departmentId },
  });
}

/** The statuses HR may set by hand; "assigned" comes only from Assign (package 25 phase 3). */
export const MANUAL_ASSET_STATUSES = ["available", "damaged", "lost", "retired"] as const;

export interface AssetUpdateInput {
  name?: string;
  condition?: string;
  status?: string;
  purchase_date?: string;
  purchase_amount?: string;
  warranty_expiry?: string;
  notes?: string;
}

/** HR corrects an asset, or retires it or marks it lost (PUT /assets/{id}). */
export async function updateAsset(id: string, input: AssetUpdateInput): Promise<AssetItem> {
  const { data } = await apiClient.put<AssetItem>(`/assets/${id}`, input);
  return data;
}
