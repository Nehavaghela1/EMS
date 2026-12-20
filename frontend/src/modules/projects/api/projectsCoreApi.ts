import { apiClient } from "../../../app/api-client";

export interface ProjectStatusItem {
  id: string;
  name: string;
  color: string;
  position: number;
  is_default: boolean;
  is_retired: boolean;
  is_closed: boolean;
}

export interface TaskListItem {
  id: string;
  project_id: string;
  name: string;
  description?: string | null;
  position: number;
  is_external: boolean;
}

export interface ProjectDashboardSummary {
  project_id: string;
  total_tasks: number;
  completed_tasks: number;
  overdue_count: number;
  open_by_status: Record<string, number>;
  by_assignee: Record<string, number>;
  completion_pct: number;
}

export const projectsCoreApi = {
  getSettings: () => apiClient.get<Record<string, unknown>>("/projects/settings"),
  updateSettings: (patch: Record<string, unknown>) =>
    apiClient.put<Record<string, unknown>>("/projects/settings", patch),
  listStatuses: () => apiClient.get<ProjectStatusItem[]>("/projects/statuses"),
  listTaskLists: (projectId: string) =>
    apiClient.get<TaskListItem[]>(`/projects/${projectId}/task-lists`),
  createSubtask: (projectId: string, payload: Record<string, unknown>) =>
    apiClient.post(`/projects/${projectId}/tasks/subtask`, payload),
  transitionTask: (taskId: string, toStatus: string) =>
    apiClient.post(`/projects/tasks/${taskId}/transition`, { to_status: toStatus }),
  getDashboardSummary: (projectId: string) =>
    apiClient.get<ProjectDashboardSummary>(`/projects/${projectId}/dashboard-summary`),
  getTaskTimeline: (taskId: string) =>
    apiClient.get<Array<{ id: string; action: string; actor_id: string | null; created_at: string | null }>>(
      `/projects/tasks/${taskId}/timeline`
    ),
};
