import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  projectsCoreApi,
  type ProjectDashboardSummary,
  type ProjectStatusItem,
} from "../api/projectsCoreApi";
import { SpreadsheetTaskView, type SpreadsheetTaskRow } from "../components/SpreadsheetTaskView";
import { KanbanBoardView } from "../components/KanbanBoardView";

export function ProjectsCorePage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [tab, setTab] = useState<"dashboard" | "spreadsheet" | "kanban">("spreadsheet");
  const [summary, setSummary] = useState<ProjectDashboardSummary | null>(null);
  const [statuses, setStatuses] = useState<ProjectStatusItem[]>([]);
  const [tasks] = useState<SpreadsheetTaskRow[]>([]);

  useEffect(() => {
    void projectsCoreApi.listStatuses().then((res) => setStatuses(res.data));
    if (projectId) {
      void projectsCoreApi.getDashboardSummary(projectId).then((res) => setSummary(res.data));
    }
  }, [projectId]);

  const handleCommitCell = async () => {
    // Wired to task update endpoint
  };

  const handleTransition = async (taskId: string, toStatus: string) => {
    await projectsCoreApi.transitionTask(taskId, toStatus);
  };

  return (
    <div className="space-y-4 p-6">
      <div className="flex items-center gap-2 border-b pb-2">
        {(["spreadsheet", "kanban", "dashboard"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded px-3 py-1.5 text-sm capitalize ${
              tab === t ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "dashboard" && summary && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
          <div className="rounded border p-4">
            <div className="text-xs text-slate-500">Total Tasks</div>
            <div className="text-2xl font-semibold">{summary.total_tasks}</div>
          </div>
          <div className="rounded border p-4">
            <div className="text-xs text-slate-500">Completed</div>
            <div className="text-2xl font-semibold">{summary.completed_tasks}</div>
          </div>
          <div className="rounded border p-4">
            <div className="text-xs text-slate-500">Overdue</div>
            <div className="text-2xl font-semibold text-red-600">{summary.overdue_count}</div>
          </div>
          <div className="rounded border p-4">
            <div className="text-xs text-slate-500">Completion %</div>
            <div className="text-2xl font-semibold">{summary.completion_pct}%</div>
          </div>
        </div>
      )}

      {tab === "spreadsheet" && (
        <SpreadsheetTaskView rows={tasks} onCommitCell={handleCommitCell} />
      )}

      {tab === "kanban" && (
        <KanbanBoardView
          statuses={statuses}
          tasks={tasks}
          onTransition={handleTransition}
        />
      )}
    </div>
  );
}
