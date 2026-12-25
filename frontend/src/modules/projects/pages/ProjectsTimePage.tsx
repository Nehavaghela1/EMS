import { useEffect, useState } from "react";
import {
  projectsTimeApi,
  type IssueItem,
  type PlanVsActualResponse,
  type RunningTimer,
  type UtilizationResponse,
  type WeeklyGridResponse,
} from "../api/projectsTimeApi";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { useAuth } from "../../../app/auth-context";
import { isoDate, weekStartOf } from "../../../shared/utils/date";

type TabKey = "weekly" | "utilization" | "plan_vs_actual" | "issues";

export function ProjectsTimePage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<TabKey>("weekly");
  const [timer, setTimer] = useState<RunningTimer | null>(null);
  const [pauseNote, setPauseNote] = useState("");
  // Package 23: weeks start on the company's day (locale.week_start_day); the server
  // aligns any date it is sent to the same day.
  const [weekStart, setWeekStart] = useState(() =>
    isoDate(weekStartOf(new Date(), user?.locale?.week_start_day ?? 1)),
  );
  const [grid, setGrid] = useState<WeeklyGridResponse | null>(null);
  const [utilization, setUtilization] = useState<UtilizationResponse | null>(null);
  const [planVsActual, setPlanVsActual] = useState<PlanVsActualResponse | null>(null);
  const [issues, setIssues] = useState<IssueItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    projectsTimeApi
      .getTimer()
      .then((res) => setTimer(res.data))
      .catch(() => {});
  }, []);

  useEffect(() => {
    setError(null);
    if (tab === "weekly") {
      projectsTimeApi
        .getWeeklyGrid(weekStart)
        .then((res) => setGrid(res.data))
        .catch(() => setError("Failed to load weekly grid"));
    } else if (tab === "utilization") {
      const end = new Date(weekStart);
      end.setDate(end.getDate() + 6);
      projectsTimeApi
        .getUtilization(weekStart, end.toISOString().slice(0, 10))
        .then((res) => setUtilization(res.data))
        .catch(() => setError("Failed to load utilization"));
    } else if (tab === "plan_vs_actual") {
      projectsTimeApi
        .getPlanVsActual()
        .then((res) => setPlanVsActual(res.data))
        .catch(() => setError("Failed to load plan vs actual"));
    } else if (tab === "issues") {
      projectsTimeApi
        .listIssues()
        .then((res) => setIssues(res.data))
        .catch(() => setError("Failed to load issues"));
    }
  }, [tab, weekStart]);

  const issueColumns: DataTableColumn<IssueItem>[] = [
    { key: "title", header: "Title", render: (i) => <span className="font-medium">{i.title}</span> },
    { key: "severity", header: "Severity", render: (i) => i.severity },
    { key: "status", header: "Status", render: (i) => i.status },
  ];
  const issueList = useListView({ entity: "issues", columns: issueColumns, rows: issues, rowKey: (i: IssueItem) => i.id });

  const handlePause = async () => {
    const res = await projectsTimeApi.pauseTimer(pauseNote || undefined);
    setTimer(res.data);
  };

  const handleResume = async () => {
    const res = await projectsTimeApi.resumeTimer();
    setTimer(res.data);
  };

  const handleStop = async () => {
    await projectsTimeApi.stopTimer();
    setTimer(null);
    setPauseNote("");
  };

  return (
    <div className="p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Projects — Time, Utilization & Issues</h1>
          <p className="text-sm text-gray-500">
            Global timer, weekly bulk entry, resource utilization, plan vs actual, and issues.
          </p>
        </div>

        {/* Global Timer Bar */}
        <div className="flex items-center gap-2 rounded-lg border px-3 py-2 bg-white shadow-sm">
          {timer ? (
            <>
              <span className="text-sm font-mono font-medium">
                {Math.floor(timer.elapsed_seconds / 3600)}h{" "}
                {Math.floor((timer.elapsed_seconds % 3600) / 60)}m
              </span>
              {timer.is_paused ? (
                <button
                  type="button"
                  onClick={handleResume}
                  className="px-2 py-1 text-xs rounded bg-blue-600 text-white"
                >
                  Resume
                </button>
              ) : (
                <>
                  <input
                    type="text"
                    value={pauseNote}
                    onChange={(e) => setPauseNote(e.target.value)}
                    placeholder="Pause note..."
                    className="border rounded px-2 py-1 text-xs"
                  />
                  <button
                    type="button"
                    onClick={handlePause}
                    className="px-2 py-1 text-xs rounded bg-amber-500 text-white"
                  >
                    Pause
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={handleStop}
                className="px-2 py-1 text-xs rounded bg-red-600 text-white"
              >
                Stop
              </button>
            </>
          ) : (
            <span className="text-xs text-gray-500">No active timer</span>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 border-b pb-2">
        {(
          [
            ["weekly", "Weekly Grid"],
            ["utilization", "Utilization"],
            ["plan_vs_actual", "Plan vs Actual"],
            ["issues", "Issues"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`px-3 py-1.5 text-sm rounded-md ${
              tab === key ? "bg-gray-900 text-white" : "text-gray-600 hover:bg-gray-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {error && <div className="p-3 rounded bg-red-50 text-red-700 text-sm">{error}</div>}

      {tab === "weekly" && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <label className="text-sm font-medium">
              Week starting:
              <input
                type="date"
                value={weekStart}
                onChange={(e) => setWeekStart(e.target.value)}
                className="ml-2 border rounded px-2 py-1 text-sm"
              />
            </label>
          </div>
          {grid && (
            <div className="overflow-x-auto border rounded-lg">
              <table className="min-w-full text-sm">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-3 py-2 text-left">Task</th>
                    {grid.dates.map((d) => (
                      <th key={d} className="px-3 py-2 text-right">
                        {d}
                      </th>
                    ))}
                    <th className="px-3 py-2 text-right font-semibold">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {grid.rows.map((row) => (
                    <tr key={row.task_id} className="border-t">
                      <td className="px-3 py-2">
                        <div className="font-medium">{row.task_title}</div>
                        <div className="text-xs text-gray-500">{row.project_name}</div>
                      </td>
                      {grid.dates.map((d) => (
                        <td key={d} className="px-3 py-2 text-right font-mono">
                          {row.days[d] ?? "0.00"}
                        </td>
                      ))}
                      <td className="px-3 py-2 text-right font-mono font-semibold">
                        {row.row_total}
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="bg-gray-50 border-t font-semibold">
                  <tr>
                    <td className="px-3 py-2">Column Totals</td>
                    {grid.dates.map((d) => (
                      <td key={d} className="px-3 py-2 text-right font-mono">
                        {grid.column_totals[d] ?? "0.00"}
                      </td>
                    ))}
                    <td className="px-3 py-2 text-right font-mono">{grid.grand_total}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          )}
        </div>
      )}

      {tab === "utilization" && utilization && (
        <div className="space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {utilization.rows.map((row) => {
              const badgeColor =
                row.status === "over_allocated"
                  ? "bg-red-100 text-red-800"
                  : row.status === "optimal"
                    ? "bg-green-100 text-green-800"
                    : "bg-gray-100 text-gray-700";
              return (
                <div key={row.employee_id} className="border rounded-lg p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{row.employee_name}</span>
                    <span className={`px-2 py-0.5 rounded text-xs font-medium ${badgeColor}`}>
                      {row.utilization_pct}%
                    </span>
                  </div>
                  <div className="text-xs text-gray-500">
                    {row.logged_hours}h / {row.capacity_hours}h capacity
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {tab === "plan_vs_actual" && planVsActual && (
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-4">
            <div className="border rounded-lg p-4">
              <div className="text-xs text-gray-500">Total Planned</div>
              <div className="text-xl font-semibold">{planVsActual.total_planned}h</div>
            </div>
            <div className="border rounded-lg p-4">
              <div className="text-xs text-gray-500">Total Actual</div>
              <div className="text-xl font-semibold">{planVsActual.total_actual}h</div>
            </div>
            <div className="border rounded-lg p-4">
              <div className="text-xs text-gray-500">Variance</div>
              <div className="text-xl font-semibold">{planVsActual.total_variance}h</div>
            </div>
          </div>
          <div className="border rounded-lg overflow-hidden">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-3 py-2 text-left">Project</th>
                  <th className="px-3 py-2 text-right">Planned</th>
                  <th className="px-3 py-2 text-right">Actual</th>
                  <th className="px-3 py-2 text-right">Variance</th>
                </tr>
              </thead>
              <tbody>
                {planVsActual.by_project.map((row) => (
                  <tr key={row.key_id} className="border-t">
                    <td className="px-3 py-2">{row.label}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.planned_hours}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.actual_hours}</td>
                    <td className="px-3 py-2 text-right font-mono">{row.variance_hours}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "issues" && (
        <div>
          <ListHeader list={issueList} />
          <DataTable
            columns={issueList.columns}
            rows={issueList.rows}
            rowKey={(i: IssueItem) => i.id}
            layout={issueList.layout}
            onResize={issueList.setWidth}
            emptyTitle="No issues"
          />
        </div>
      )}
    </div>
  );
}
