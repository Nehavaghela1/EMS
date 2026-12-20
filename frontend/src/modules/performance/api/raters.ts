import { apiClient } from '../../../app/api-client';

/** Choosing multi-raters for one employee in one cycle (D1). The server enforces who may
 * choose, the maximum, and the peer and reach rules (D2); the screen shows its answer. */

export interface RaterRow {
  id: string;
  cycle_id: string;
  employee_id: string;
  rater_id: string;
  rater_type_id: string;
  status: string;
  declined_reason: string | null;
  selected_by: string;
  rater_name: string | null;
}

export interface RaterType {
  id: string;
  name: string;
}

export async function listRaters(cycleId: string, employeeId: string): Promise<RaterRow[]> {
  const { data } = await apiClient.get<RaterRow[]>(`/performance/cycles/${cycleId}/raters`, {
    params: { employee_id: employeeId },
  });
  return data;
}

export async function addRater(cycleId: string, employeeId: string, raterId: string, raterTypeId: string): Promise<RaterRow> {
  const { data } = await apiClient.post<RaterRow>(`/performance/cycles/${cycleId}/raters`, {
    employee_id: employeeId,
    rater_id: raterId,
    rater_type_id: raterTypeId,
  });
  return data;
}

export async function removeRater(id: string): Promise<void> {
  await apiClient.delete(`/performance/raters/${id}`);
}

export async function listRaterTypes(): Promise<RaterType[]> {
  const { data } = await apiClient.get<RaterType[]>('/performance/multi-rater-types');
  return data;
}
