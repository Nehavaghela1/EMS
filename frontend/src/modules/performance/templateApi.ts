import { apiClient } from "../../app/api-client";

export interface AppraisalTemplate {
  id: string;
  company_id: string;
  name: string;
  description: string | null;
  includes_self_review: boolean;
  includes_multi_rater: boolean;
  includes_manager_review: boolean;
  includes_normalization: boolean;
  is_active: boolean;
  multi_rater_selected_by: "employee_or_manager" | "manager_only";
  multi_rater_min: number;
  multi_rater_max: number;
  multi_rater_add_reportees_default: boolean;
  multi_rater_can_view_self_appraisal: boolean;
  weights_enabled: boolean;
  created_at: string;
}

export interface MultiRaterType {
  id: string;
  name: string;
  disable_decline_rating: boolean;
  display_order: number;
}

export interface MyAppraisalData {
  cycle_id: string | null;
  cycle_name: string | null;
  self_review_deadline: string | null;
  manager_review_deadline: string | null;
  includes_self_review: boolean;
  includes_multi_rater: boolean;
  includes_manager_review: boolean;
  sections: Array<{
    id: string;
    review_type: string;
    method: string;
    enabled: boolean;
  }>;
  multi_raters: Array<{ id: string; status: string }> | null;
}

export async function listAppraisalTemplates(): Promise<AppraisalTemplate[]> {
  const { data } = await apiClient.get<AppraisalTemplate[]>("/api/v1/performance/templates");
  return data;
}

export async function createAppraisalTemplate(payload: {
  name: string;
  description?: string | null;
  includes_self_review?: boolean;
  includes_multi_rater?: boolean;
  includes_manager_review?: boolean;
  weights_enabled?: boolean;
  publish_mode?: "manual" | "automatic";
  allow_employee_feedback?: boolean;
}): Promise<AppraisalTemplate> {
  const { data } = await apiClient.post<AppraisalTemplate>(
    "/api/v1/performance/templates",
    payload
  );
  return data;
}

export async function duplicateAppraisalTemplate(id: string): Promise<AppraisalTemplate> {
  const { data } = await apiClient.post<AppraisalTemplate>(
    `/api/v1/performance/templates/${id}/duplicate`
  );
  return data;
}

export async function deleteAppraisalTemplate(id: string): Promise<void> {
  await apiClient.delete(`/api/v1/performance/templates/${id}`);
}

export async function listMultiRaterTypes(): Promise<MultiRaterType[]> {
  const { data } = await apiClient.get<MultiRaterType[]>(
    "/api/v1/performance/multi-rater-types"
  );
  return data;
}

export async function createMultiRaterType(payload: {
  name: string;
  disable_decline_rating?: boolean;
}): Promise<MultiRaterType> {
  const { data } = await apiClient.post<MultiRaterType>(
    "/api/v1/performance/multi-rater-types",
    payload
  );
  return data;
}

export async function fetchMyAppraisal(): Promise<MyAppraisalData> {
  const { data } = await apiClient.get<MyAppraisalData>("/api/v1/performance/my-appraisal");
  return data;
}
