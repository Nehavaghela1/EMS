import { apiClient } from "../../app/api-client";

/**
 * Saved views ("Create View"): one per list screen and person, shared with nobody,
 * everyone, or chosen users, departments, roles or locations. Who may read a view is
 * decided by the server (platform service), never by what this client sends.
 */

/** Every list screen that takes a saved view (package 20, O24). The same list lives in
 * `app/modules/platform/schemas.py` (`SavedViewEntity`); a new list adds its key to both. */
export const SAVED_VIEW_ENTITIES = [
  "employees",
  "departments",
  "designations",
  "grades",
  "employment_types",
  "locations",
  "groups",
  "leaves",
  "attendance",
  "regularizations",
  "shifts",
  "holidays",
  "optional_holidays",
  "assets",
  "my_assets",
  "asset_requests",
  "asset_damage",
  "asset_depreciation",
  "asset_categories",
  "support_tickets",
  "payroll_runs",
  "payroll_inputs",
  "payroll_adjustments",
  "bonuses",
  "recoveries",
  "payroll_holds",
  "payslips",
  "payments",
  "payment_records",
  "reimbursements",
  "raises",
  "settlements",
  "letters",
  "letter_requests",
  "profile_changes",
  "clearance_items",
  "clearance_queue",
  "resignations",
  "projects",
  "tasks",
  "task_lists",
  "issues",
  "timesheets",
  "time_entries",
  "performance_cycles",
  "appraisal_cycles",
  "appraisal_templates",
  "reviews",
  "cycle_approvals",
  "goals",
  "team_goals",
  "kras",
  "skills",
  "feedback",
  "performance_summaries",
  "approvals",
  "approval_workflows",
  "audit_log",
  "people",
  "candidates",
  "shift_schedule",
  "attendance_report",
] as const;
export type SavedViewEntity = (typeof SAVED_VIEW_ENTITIES)[number];
export type ViewDensity = "comfortable" | "compact";

/** How the table is drawn (O29, O30), stored with the view. */
export interface ViewLayout {
  /** Column widths in pixels, by column key (48 to 800). */
  widths: Record<string, number>;
  /** Leading columns that stay in place while the table scrolls sideways (0 to 2). */
  frozen: number;
  density: ViewDensity;
}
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
  is_company_default: boolean;
  visibility: SavedViewVisibility;
  columns: string[];
  criteria: Criterion[];
  layout: ViewLayout;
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
  layout: ViewLayout;
}

export async function listSavedViews(entity: SavedViewEntity): Promise<SavedView[]> {
  const { data } = await apiClient.get<SavedView[]>("/saved-views", { params: { entity } });
  return data;
}

export async function createSavedView(input: SavedViewInput): Promise<SavedView> {
  const { data } = await apiClient.post<SavedView>("/saved-views", input);
  return data;
}

export async function updateSavedView(id: string, input: Partial<Omit<SavedViewInput, "entity">>): Promise<SavedView> {
  const { data } = await apiClient.patch<SavedView>(`/saved-views/${id}`, input);
  return data;
}

export async function deleteSavedView(id: string): Promise<void> {
  await apiClient.delete(`/saved-views/${id}`);
}

/** O33: make a view (shared with everyone) what the whole company sees first. */
export async function setCompanyDefaultView(id: string): Promise<SavedView> {
  const { data } = await apiClient.put<SavedView>(`/saved-views/${id}/company-default`);
  return data;
}

export async function clearCompanyDefaultView(id: string): Promise<SavedView> {
  const { data } = await apiClient.delete<SavedView>(`/saved-views/${id}/company-default`);
  return data;
}

export interface ViewExportInput {
  entity: SavedViewEntity;
  view_id: string | null;
  columns: { key: string; label: string }[];
  rows: string[][];
}

/** O31: the list as it is on screen, as a CSV file. The server masks bank, PAN and
 * Aadhaar columns and makes every cell spreadsheet-safe (O34); it records the export. */
export async function exportSavedView(input: ViewExportInput): Promise<void> {
  const response = await apiClient.post<Blob>("/saved-views/export", input, { responseType: "blob" });
  const disposition = String(response.headers?.["content-disposition"] ?? "");
  const match = /filename="([^"]+)"/.exec(disposition);
  const url = window.URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", match?.[1] ?? `${input.entity}.csv`);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
