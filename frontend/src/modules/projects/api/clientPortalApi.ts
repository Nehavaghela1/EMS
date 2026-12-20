import { apiClient } from "../../../app/api-client";

export interface ClientProject {
  id: string;
  name: string;
  description: string | null;
  status: string;
  start_date: string | null;
  end_date: string | null;
  modules: Record<string, boolean>;
}

export interface ClientTask {
  id: string;
  project_id: string;
  title: string;
  description: string | null;
  status: string;
  priority: string;
  due_date: string | null;
  created_at: string;
}

export interface ClientMilestone {
  id: string;
  project_id: string;
  title: string;
  description: string | null;
  due_date: string | null;
  status: string;
  completion_percentage: string;
}

export const clientPortalApi = {
  listProjects: () => apiClient.get<ClientProject[]>("/projects/portal/projects"),
  listTasks: (projectId: string) =>
    apiClient.get<ClientTask[]>(`/projects/portal/projects/${projectId}/tasks`),
  listMilestones: (projectId: string) =>
    apiClient.get<ClientMilestone[]>(`/projects/portal/projects/${projectId}/milestones`),
};
