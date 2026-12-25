import { apiClient } from "../../app/api-client";

/**
 * Saved views ("Create View"): one per list screen and person, shared with nobody,
 * everyone, or chosen users, departments, roles or locations. Who may read a view is
 * decided by the server (platform service), never by what this client sends.
 */

export type SavedViewEntity = "employees" | "departments" | "designations" | "leaves" | "attendance" | "assets" | "support_tickets";
export type SavedViewVisibility = "private" | "everyone" | "specific";
export type CriterionOperator =
  | "equals"
  | "not_equals"
  | "contains"
  | "starts_with"
  | "greater_than"
  | "less_than"
  | "is_empty"
  | "is_not_empty";

export interface Criterion {
  field: string;
  operator: CriterionOperator;
  value: string;
}

/** Exactly one key is set. */
export interface SavedViewShare {
  user_id?: string;
  department_id?: string;
  role?: string;
  location_id?: string;
}

export interface SavedView {
  id: string;
  entity: SavedViewEntity;
  name: string;
  is_default: boolean;
  visibility: SavedViewVisibility;
  columns: string[];
  criteria: Criterion[];
  shares: SavedViewShare[];
  created_by: string;
  is_mine: boolean;
  created_at: string;
  updated_at: string;
}

export interface SavedViewInput {
  entity: SavedViewEntity;
  name: string;
  is_default: boolean;
  visibility: SavedViewVisibility;
  columns: string[];
  criteria: Criterion[];
  shares: SavedViewShare[];
}

export async function listSavedViews(entity: SavedViewEntity): Promise<SavedView[]> {
  const { data } = await apiClient.get<SavedView[]>("/saved-views", { params: { entity } });
  return data;
}

export async function createSavedView(input: SavedViewInput): Promise<SavedView> {
  const { data } = await apiClient.post<SavedView>("/saved-views", input);
  return data;
}

export async function updateSavedView(id: string, input: Omit<SavedViewInput, "entity">): Promise<SavedView> {
  const { data } = await apiClient.patch<SavedView>(`/saved-views/${id}`, input);
  return data;
}

export async function deleteSavedView(id: string): Promise<void> {
  await apiClient.delete(`/saved-views/${id}`);
}
