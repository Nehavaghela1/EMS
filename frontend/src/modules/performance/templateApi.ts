import { apiClient } from "../../app/api-client";

export type EvaluationMethod = "kra" | "goals" | "competency" | "review_questions";
export type ReviewType = "self" | "multi_rater" | "manager";

export const EVALUATION_METHODS: { id: EvaluationMethod; label: string }[] = [
  { id: "kra", label: "KRA" },
  { id: "goals", label: "Goals" },
  { id: "competency", label: "Competency" },
  { id: "review_questions", label: "Review questions" },
];

export interface TemplateSettings {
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
  rating_type: string | null;
  rating_decimal_places: number | null;
  rating_allow_na: boolean;
  restrict_editing_final_rating: boolean;
  normalization_distribution: Record<string, string> | null;
  publish_mode: "manual" | "automatic";
  allow_employee_feedback: boolean;
  round_off_score: boolean;
  hide_score_from_appraisee: boolean;
  hide_score_from_multi_raters: boolean;
  hide_score_from_reviewers: boolean;
  include_empty_modules: boolean;
  show_rating_guideline: boolean;
}

export interface AppraisalTemplate extends TemplateSettings {
  id: string;
  company_id: string;
  created_at: string;
  /** How many cycles use this template. A template in use cannot change structure. */
  cycle_count: number;
}

export interface TemplateSection {
  review_type: ReviewType;
  method: EvaluationMethod;
  enabled: boolean;
  has_ratings: boolean;
  has_comments: boolean;
  ratings_mandatory: boolean;
  comments_mandatory: boolean;
  display_order: number;
  guideline_document_url: string | null;
}

export interface ReviewerLevel {
  level_order: number;
  source: string;
  depth: number;
  requires_approval: boolean;
}

export interface RatingBand {
  name: string;
  min_score: string;
  max_score: string;
  display_order: number;
}

export interface TemplateWeight {
  method: EvaluationMethod;
  weight: string;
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
  sections: Array<TemplateSection & { id: string }>;
  multi_raters: Array<{ id: string; status: string }> | null;
  show_rating_guideline: boolean;
  rating_guideline: Array<RatingBand & { id: string }> | null;
}

const BASE = "/performance/templates";

export async function listAppraisalTemplates(): Promise<AppraisalTemplate[]> {
  const { data } = await apiClient.get<AppraisalTemplate[]>(BASE);
  return data;
}

export async function getAppraisalTemplate(id: string): Promise<AppraisalTemplate> {
  const { data } = await apiClient.get<AppraisalTemplate>(`${BASE}/${id}`);
  return data;
}

export async function createAppraisalTemplate(
  payload: TemplateSettings,
): Promise<AppraisalTemplate> {
  const { data } = await apiClient.post<AppraisalTemplate>(BASE, payload);
  return data;
}

export async function updateAppraisalTemplate(
  id: string,
  payload: Partial<TemplateSettings>,
): Promise<AppraisalTemplate> {
  const { data } = await apiClient.put<AppraisalTemplate>(`${BASE}/${id}`, payload);
  return data;
}

export async function duplicateAppraisalTemplate(id: string): Promise<AppraisalTemplate> {
  const { data } = await apiClient.post<AppraisalTemplate>(`${BASE}/${id}/duplicate`);
  return data;
}

export async function deleteAppraisalTemplate(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`);
}

export async function getTemplateSections(id: string): Promise<TemplateSection[]> {
  const { data } = await apiClient.get<TemplateSection[]>(`${BASE}/${id}/sections`);
  return data;
}

export async function saveTemplateSections(
  id: string,
  items: TemplateSection[],
): Promise<TemplateSection[]> {
  const { data } = await apiClient.put<TemplateSection[]>(`${BASE}/${id}/sections`, items);
  return data;
}

export async function getReviewerLevels(id: string): Promise<ReviewerLevel[]> {
  const { data } = await apiClient.get<ReviewerLevel[]>(`${BASE}/${id}/reviewer-levels`);
  return data;
}

export async function saveReviewerLevels(
  id: string,
  items: ReviewerLevel[],
): Promise<ReviewerLevel[]> {
  const { data } = await apiClient.put<ReviewerLevel[]>(`${BASE}/${id}/reviewer-levels`, items);
  return data;
}

export async function getRatingBands(id: string): Promise<RatingBand[]> {
  const { data } = await apiClient.get<RatingBand[]>(`${BASE}/${id}/rating-bands`);
  return data;
}

export async function saveRatingBands(id: string, items: RatingBand[]): Promise<RatingBand[]> {
  const { data } = await apiClient.put<RatingBand[]>(`${BASE}/${id}/rating-bands`, items);
  return data;
}

export async function getTemplateWeights(id: string): Promise<TemplateWeight[]> {
  const { data } = await apiClient.get<TemplateWeight[]>(`${BASE}/${id}/weights`);
  return data;
}

export async function saveTemplateWeights(
  id: string,
  items: TemplateWeight[],
): Promise<TemplateWeight[]> {
  const { data } = await apiClient.put<TemplateWeight[]>(`${BASE}/${id}/weights`, items);
  return data;
}

export async function listMultiRaterTypes(): Promise<MultiRaterType[]> {
  const { data } = await apiClient.get<MultiRaterType[]>("/performance/multi-rater-types");
  return data;
}

export async function createMultiRaterType(payload: {
  name: string;
  disable_decline_rating?: boolean;
}): Promise<MultiRaterType> {
  const { data } = await apiClient.post<MultiRaterType>(
    "/performance/multi-rater-types",
    payload,
  );
  return data;
}

export async function fetchMyAppraisal(): Promise<MyAppraisalData> {
  const { data } = await apiClient.get<MyAppraisalData>("/performance/my-appraisal");
  return data;
}
