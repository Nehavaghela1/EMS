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
  const { data } = await apiClient.get<AssetItem[]>("/api/v1/assets", { params });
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
  const { data } = await apiClient.post<AssetItem>("/api/v1/assets", payload);
  return data;
}

export async function issueAsset(
  assetId: string,
  payload: { employee_id: string; condition_out?: string; notes?: string }
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/api/v1/assets/${assetId}/issue`,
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
    `/api/v1/assets/assignments/${assignmentId}/return`,
    payload
  );
  return data;
}

export async function waiveAsset(
  assignmentId: string,
  reason: string
): Promise<AssetAssignmentItem> {
  const { data } = await apiClient.post<AssetAssignmentItem>(
    `/api/v1/assets/assignments/${assignmentId}/waive`,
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
    `/api/v1/assets/assignments/${assignmentId}/fnf-override`,
    { recovery_amount, reason }
  );
  return data;
}

export async function listEmployeeAssets(
  employeeId: string,
  openOnly = false
): Promise<AssetAssignmentItem[]> {
  const { data } = await apiClient.get<AssetAssignmentItem[]>(
    `/api/v1/assets/employees/${employeeId}`,
    { params: { open_only: openOnly } }
  );
  return data;
}
