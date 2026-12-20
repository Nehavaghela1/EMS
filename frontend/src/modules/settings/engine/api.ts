import { apiClient } from "../../../app/api-client";
import type { CompanySetting, SettingOverride, SettingValue } from "../../identity/api";

/**
 * The settings engine (package 11). Every value shown on the settings screens comes
 * from these calls: the precedence chain is resolved on the server, never here
 * (rule 13).
 */

const BASE = "/companies/me/settings";
const k = (key: string) => `${BASE}/${encodeURIComponent(key)}`;

export type SettingSource = "company" | "default";
export type ScopeType = SettingOverride["scope_type"];

export interface EngineSetting extends CompanySetting {
  box: string;
  page: string;
  source: SettingSource;
  choice_labels: Record<string, string>;
  consequence: Record<string, string>;
  allow_custom: boolean;
  override_scopes: ScopeType[];
  depends_on: string | null;
  depends_on_values: SettingValue[];
  is_active: boolean;
  inactive_reason: string | null;
  affects_pay: boolean;
  importable: boolean;
  last_changed_by: string | null;
  last_changed_at: string | null;
}

export interface SettingBoxPage {
  id: string;
  name: string;
  setting_count: number;
}

export interface SettingBox {
  id: string;
  name: string;
  description: string;
  pages: SettingBoxPage[];
  setting_count: number;
  changed_count: number;
}

export interface EngineSettings {
  settings: EngineSetting[];
  boxes: SettingBox[];
}

export interface EngineOverride {
  id: string;
  key: string;
  scope_type: ScopeType;
  scope_value: string;
  value: SettingValue;
  note: string | null;
  scope_label: string;
  set_by: string | null;
  set_at: string | null;
}

export interface EngineOverrides {
  key: string;
  overrides: EngineOverride[];
  company_value: SettingValue;
  company_source: SettingSource;
}

export interface EffectiveSetting {
  key: string;
  label: string;
  box: string;
  page: string;
  value: SettingValue;
  source: "override" | "company" | "default";
  scope_type: ScopeType | null;
  scope_value: string | null;
  scope_label: string | null;
  rule_explanation: string;
  set_by: string | null;
  set_at: string | null;
  also_matched: string[];
  is_active: boolean;
}

export interface EffectiveSettings {
  employee_id: string;
  employee_name: string;
  settings: EffectiveSetting[];
}

export interface HistoryEntry {
  at: string;
  actor: string | null;
  action: string;
  key: string;
  label: string;
  box: string;
  page: string;
  scope_type: string;
  scope_value: string | null;
  scope_label: string | null;
  old_value: SettingValue | null;
  new_value: SettingValue | null;
}

export interface SettingImpact {
  key: string;
  affects_pay: boolean;
  applies_from: string | null;
  finalized_through: string | null;
  runs_awaiting_approval: number;
  message: string;
}

export interface SearchResult {
  key: string;
  label: string;
  description: string;
  box: string;
  box_name: string;
  page: string;
  page_name: string;
}

export interface SettingsExport {
  format: "ems-pro-settings";
  version: 1;
  exported_at: string;
  country: string;
  settings: Record<string, SettingValue>;
}

export interface ImportRow {
  key: string;
  label: string;
  box: string;
  page: string;
  current: SettingValue | null;
  incoming: unknown;
  action: "change" | "unchanged" | "excluded" | "error";
  reason: string | null;
}

export interface ImportPreview {
  rows: ImportRow[];
  change_count: number;
  excluded_count: number;
  error_count: number;
}

export async function getEngineSettings(opts: { changedOnly?: boolean } = {}): Promise<EngineSettings> {
  const params = opts.changedOnly ? { changed_only: true } : undefined;
  const { data } = await apiClient.get<EngineSettings>(BASE, { params });
  return data;
}

/** One company value; `null` puts it back to the default. */
export async function setSettingValue(key: string, value: SettingValue | null): Promise<EngineSettings> {
  const { data } = await apiClient.put<EngineSettings>(k(key), { value });
  return data;
}

export async function resetSettings(keys: string[]): Promise<EngineSettings> {
  const { data } = await apiClient.post<EngineSettings>(`${BASE}/reset`, { keys });
  return data;
}

export async function getOverrides(key: string): Promise<EngineOverrides> {
  const { data } = await apiClient.get<EngineOverrides>(`${k(key)}/overrides`);
  return data;
}

export async function addOverride(
  key: string,
  item: { scope_type: ScopeType; scope_value: string; value: SettingValue; note?: string | null },
): Promise<EngineOverrides> {
  const { data } = await apiClient.post<EngineOverrides>(`${k(key)}/overrides`, item);
  return data;
}

export async function removeOverride(key: string, overrideId: string): Promise<EngineOverrides> {
  const { data } = await apiClient.delete<EngineOverrides>(`${k(key)}/overrides/${overrideId}`);
  return data;
}

export async function getEffectiveSettings(employeeId: string): Promise<EffectiveSettings> {
  const { data } = await apiClient.get<EffectiveSettings>(`${BASE}/effective`, {
    params: { employee_id: employeeId },
  });
  return data;
}

export async function getSettingHistory(key: string): Promise<HistoryEntry[]> {
  const { data } = await apiClient.get<{ entries: HistoryEntry[] }>(`${k(key)}/history`);
  return data.entries;
}

export async function getRecentChanges(limit = 6): Promise<HistoryEntry[]> {
  const { data } = await apiClient.get<{ entries: HistoryEntry[] }>(`${BASE}/recent`, { params: { limit } });
  return data.entries;
}

export async function getSettingImpact(key: string): Promise<SettingImpact> {
  const { data } = await apiClient.get<SettingImpact>(`${k(key)}/impact`);
  return data;
}

export async function searchSettings(q: string): Promise<SearchResult[]> {
  const { data } = await apiClient.get<{ results: SearchResult[] }>(`${BASE}/search`, { params: { q } });
  return data.results;
}

export async function exportSettings(): Promise<SettingsExport> {
  const { data } = await apiClient.get<SettingsExport>(`${BASE}/export`);
  return data;
}

export async function previewSettingsImport(settings: Record<string, unknown>): Promise<ImportPreview> {
  const { data } = await apiClient.post<ImportPreview>(`${BASE}/import/preview`, { settings });
  return data;
}

export async function applySettingsImport(
  settings: Record<string, unknown>,
): Promise<{ applied: number; skipped: number }> {
  const { data } = await apiClient.post<{ applied: number; skipped: number }>(`${BASE}/import/apply`, {
    settings,
  });
  return data;
}

export const SETTINGS_QUERY_KEY = ["settings-engine"] as const;
