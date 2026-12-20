import { apiClient } from "../../../app/api-client";

export interface RunningTimer {
  id: string;
  task_id: string;
  project_id: string;
  started_at: string;
  accumulated_seconds: number;
  paused_at: string | null;
  pause_note: string | null;
  is_paused: boolean;
  elapsed_seconds: number;
}

export interface TimerStopResult {
  time_entry_id: string;
  hours: string;
  is_auto_stopped: boolean;
  pause_note: string | null;
}

export interface WeeklyGridRow {
  task_id: string;
  task_title: string;
  project_id: string;
  project_name: string;
  days: Record<string, string>;
  row_total: string;
}

export interface WeeklyGridResponse {
  week_start: string;
  week_end: string;
  dates: string[];
  rows: WeeklyGridRow[];
  column_totals: Record<string, string>;
  grand_total: string;
}

export interface EmployeeUtilizationRow {
  employee_id: string;
  employee_name: string;
  capacity_hours: string;
  logged_hours: string;
  utilization_pct: string;
  status: "under_utilized" | "optimal" | "over_allocated";
}

export interface UtilizationResponse {
  start_date: string;
  end_date: string;
  optimal_min_pct: number;
  optimal_max_pct: number;
  rows: EmployeeUtilizationRow[];
}

export interface PlanVsActualRow {
  key_id: string;
  label: string;
  planned_hours: string;
  actual_hours: string;
  variance_hours: string;
}

export interface PlanVsActualResponse {
  by_task: PlanVsActualRow[];
  by_project: PlanVsActualRow[];
  by_person: PlanVsActualRow[];
  total_planned: string;
  total_actual: string;
  total_variance: string;
}

export interface IssueItem {
  id: string;
  project_id: string;
  title: string;
  description: string | null;
  severity: string;
  status: string;
  reporter_id: string | null;
  assigned_to: string | null;
  due_date: string | null;
  created_at: string;
}

export const projectsTimeApi = {
  getTimer: () => apiClient.get<RunningTimer | null>("/projects/time/timer"),
  startTimer: (task_id: string) =>
    apiClient.post<RunningTimer>("/projects/time/timer/start", { task_id }),
  pauseTimer: (pause_note?: string) =>
    apiClient.post<RunningTimer>("/projects/time/timer/pause", { pause_note }),
  resumeTimer: () => apiClient.post<RunningTimer>("/projects/time/timer/resume", {}),
  stopTimer: () => apiClient.post<TimerStopResult>("/projects/time/timer/stop", {}),

  getWeeklyGrid: (week_start: string) =>
    apiClient.get<WeeklyGridResponse>("/projects/time/weekly-grid", {
      params: { week_start },
    }),
  saveWeeklyGrid: (
    week_start: string,
    cells: Array<{ task_id: string; entry_date: string; hours: number; is_billable?: boolean }>,
  ) => apiClient.post<WeeklyGridResponse>("/projects/time/weekly-grid", { week_start, cells }),
  copyPreviousWeek: (target_week_start: string) =>
    apiClient.post<Array<{ task_id: string; task_title: string; project_id: string; project_name: string }>>(
      "/projects/time/weekly-grid/copy-previous",
      { target_week_start },
    ),

  getUtilization: (start_date: string, end_date: string) =>
    apiClient.get<UtilizationResponse>("/projects/time/utilization", {
      params: { start_date, end_date },
    }),
  rebalanceTask: (
    task_id: string,
    target_employee_id: string,
    start_date: string,
    end_date: string,
  ) =>
    apiClient.post<UtilizationResponse>("/projects/time/utilization/rebalance", {
      task_id,
      target_employee_id,
      start_date,
      end_date,
    }),

  getPlanVsActual: (project_id?: string) =>
    apiClient.get<PlanVsActualResponse>("/projects/time/plan-vs-actual", {
      params: project_id ? { project_id } : undefined,
    }),

  listIssues: (project_id?: string) =>
    apiClient.get<IssueItem[]>("/projects/issues", {
      params: project_id ? { project_id } : undefined,
    }),
  createIssue: (payload: {
    project_id: string;
    title: string;
    description?: string;
    severity: string;
  }) => apiClient.post<IssueItem>("/projects/issues", payload),
};
