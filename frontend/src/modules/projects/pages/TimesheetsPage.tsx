import { useEffect, useState, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import {
  fetchTimeEntries, createTimeEntry, approveRejectTimeEntry,
  fetchProjects, fetchTasks
} from "../api";
import type { TimeEntry, Project, Task } from "../types";
import { listEmployees, type Employee } from "../../hr/api";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { useTimer } from "../../../app/timer-context";
import { formatDate, formatDateTime, weekStartOf } from "../../../shared/utils/date";
import { canGrant } from "../../../app/useCan";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { BulkActionsBar } from "../../../shared/components/BulkActionsBar";
import { useListView } from "../../../shared/components/useListView";

export function TimesheetsPage() {
  const [entries, setEntries] = useState<TimeEntry[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);
  // The Team sub-navbar opens the approval queue directly (?tab=approval, package UI-03).
  const [searchParams] = useSearchParams();
  const tabParam = searchParams.get("tab") === "approval" ? "approval" : "log";
  const [activeTab, setActiveTab] = useState<"log" | "approval">(tabParam);
  useEffect(() => setActiveTab(tabParam), [tabParam]);

  // Form State with 3 Modes: duration, range, stopwatch
  const [timeInputMode, setTimeInputMode] = useState<"duration" | "range" | "stopwatch">("duration");
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [logDate, setLogDate] = useState(new Date().toISOString().slice(0, 10));
  const [hours, setHours] = useState("");
  const [startTime, setStartTime] = useState("09:00");
  const [endTime, setEndTime] = useState("17:00");
  const [breakMinutes, setBreakMinutes] = useState("60");
  const [description, setDescription] = useState("");
  const [isBillable, setIsBillable] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  // Approvals Queue: drawer + reject reason prompt + bulk selection
  const [drawerEntry, setDrawerEntry] = useState<TimeEntry | null>(null);
  // Package 25 (finding 8): the approver's choice to pay the open entry as overtime.
  const [payAsOvertime, setPayAsOvertime] = useState(false);
  // Every way of opening an entry starts from what that entry already has.
  useEffect(() => {
    setPayAsOvertime(Boolean(drawerEntry?.is_overtime));
  }, [drawerEntry?.id, drawerEntry?.is_overtime]);
  const [rejectTarget, setRejectTarget] = useState<TimeEntry | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectBusy, setRejectBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState<Record<string, boolean>>({});
  const [actionMenuOpen, setActionMenuOpen] = useState<string | null>(null);

  const { user } = useAuth();
  const { notify } = useToast();
  const { activeTimer, startTimer, stopTimer, formatTime, elapsedSeconds } = useTimer();
  const isManagerOrAdmin = canGrant(user, "projects.time_entries", "operate", "team");
  // Logging time needs operate on time entries; with view only the buttons are hidden.
  const canLog = canGrant(user, "projects.time_entries", "operate");

  const employeeMap = useMemo(() => {
    const map = new Map<string, Employee>();
    for (const emp of employees) {
      map.set(emp.id, emp);
    }
    return map;
  }, [employees]);

  async function loadData() {
    try {
      setLoading(true);
      const [entryData, projectData, empData] = await Promise.all([
        fetchTimeEntries(),
        fetchProjects("active"),
        listEmployees({ page: 1, limit: 100 }).catch(() => ({ items: [] }))
      ]);
      setEntries(entryData);
      setProjects(projectData);
      setEmployees(empData.items || []);
    } catch (err: any) {
      notify(err?.response?.data?.error?.message || err?.message || "Failed to load timesheets", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  useEffect(() => {
    if (!selectedProjectId) {
      setTasks([]);
      return;
    }
    fetchTasks(selectedProjectId)
      .then(setTasks)
      .catch(() => setTasks([]));
  }, [selectedProjectId]);

  async function handleLogTime(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedProjectId || !hours || !logDate) {
      notify("Project, date and hours are required", "error");
      return;
    }
    const parsedHours = parseFloat(hours);
    if (parsedHours <= 0 || parsedHours > 24) {
      notify("Hours must be between 0.1 and 24", "error");
      return;
    }

    // 1. Check existing logged hours on that date for this employee
    const currentEmpId = user?.employee?.id;
    const sameDayEntries = entries.filter((ent) => {
      if (ent.date !== logDate) return false;
      if (currentEmpId && ent.employee_id) {
        return ent.employee_id === currentEmpId;
      }
      return true;
    });
    const currentDaySum = sameDayEntries.reduce((acc, curr) => acc + (Number(curr.hours) || 0), 0);
    if (currentDaySum + parsedHours > 14.0) {
      notify(
        `Total logged time across all projects cannot exceed 14 hours per day. (Currently logged: ${currentDaySum.toFixed(1)}h, trying to add: ${parsedHours}h)`,
        "error"
      );
      return;
    }

    // 2. Prompt confirmation if single entry exceeds 10 hours
    if (parsedHours > 10) {
      const confirmed = window.confirm(
        `This single entry is ${parsedHours} hours (longer than a standard shift). Are you sure you want to log this duration?`
      );
      if (!confirmed) return;
    }

    try {
      setSubmitting(true);
      await createTimeEntry({
        project_id: selectedProjectId,
        task_id: selectedTaskId || undefined,
        date: logDate,
        hours: parsedHours,
        description: description || undefined,
        is_billable: isBillable,
      });
      notify("Time entry logged successfully!", "success");
      setHours("");
      setDescription("");
      loadData();
    } catch (err: any) {
      notify(err?.response?.data?.error?.message || err?.message || "Failed to log time entry", "error");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApproveReject(
    entryId: string,
    statusAction: "approved" | "rejected",
    rejectionReason?: string,
    overtime?: boolean,
  ) {
    // Optimistic update: flip the badge immediately
    setEntries((prev) =>
      prev.map((e) => (e.id === entryId ? { ...e, status: statusAction } : e))
    );
    setActionBusy((prev) => ({ ...prev, [entryId]: true }));
    try {
      if (overtime === undefined) await approveRejectTimeEntry(entryId, statusAction, rejectionReason);
      else await approveRejectTimeEntry(entryId, statusAction, rejectionReason, overtime);
      notify(
        statusAction === "approved" ? "Time entry approved ✅" : "Time entry rejected.",
        statusAction === "approved" ? "success" : "info",
      );
      // Close drawer/modal if the acted-on entry is open
      setDrawerEntry((prev) => (prev?.id === entryId ? null : prev));
      setRejectTarget(null);
      setRejectReason("");
    } catch (err: any) {
      // Roll back the optimistic update on failure
      notify(err?.response?.data?.error?.message || `Failed to ${statusAction} entry`, "error");
      loadData();
    } finally {
      setActionBusy((prev) => ({ ...prev, [entryId]: false }));
    }
  }

  // Bulk approve (package 20): the shared bar hands over the selected rows; only
  // submitted entries wait for approval, so the others are left as they are.
  async function handleBulkApprove(rows: TimeEntry[]) {
    const pending = rows.filter((r) => r.status === "submitted");
    let successCount = 0;
    for (const entry of pending) {
      try {
        await approveRejectTimeEntry(entry.id, "approved");
        successCount++;
      } catch (e) {
        console.error(`Failed to approve ${entry.id}`, e);
      }
    }
    notify(`Successfully approved ${successCount} timesheet entries!`, "success");
    await loadData();
  }

  const statusBadges: Record<string, string> = {
    approved: "badge-success",
    submitted: "badge-warning",
    draft: "badge-muted",
    rejected: "badge-danger",
  };

  // "My Time Logs" shows only the signed-in person's own entries (BUG-086); the
  // list API also returns a manager's team for the approvals queue.
  const myEmployeeId = user?.employee?.id ?? null;
  const myEntries = myEmployeeId ? entries.filter((e) => e.employee_id === myEmployeeId) : entries;
  const teamEntries = myEmployeeId ? entries.filter((e) => e.employee_id !== myEmployeeId) : entries;
  // Only submitted entries wait for approval; a draft is still the employee's (BUG-087).
  const pendingEntries = teamEntries.filter((e) => e.status === "submitted");

  // Overtime helper: Calculate Monday-Sunday total approved/submitted hours for employee in that date's week
  function isWeeklyOvertime(entry: TimeEntry): boolean {
    if (!entry.date) return false;
    const d = new Date(entry.date);
    // The week runs from the company's first day (locale.week_start_day, package 23).
    const monday = weekStartOf(d, user?.locale?.week_start_day ?? 1);
    monday.setHours(0, 0, 0, 0);

    const sunday = new Date(monday);
    sunday.setDate(monday.getDate() + 6);
    sunday.setHours(23, 59, 59, 999);

    const mondayStr = monday.toISOString().slice(0, 10);
    const sundayStr = sunday.toISOString().slice(0, 10);

    const empId = entry.employee_id;
    const weekTotal = entries
      .filter((e) => e.employee_id === empId && e.date >= mondayStr && e.date <= sundayStr)
      .reduce((acc, curr) => acc + (Number(curr.hours) || 0), 0);

    return weekTotal > 40;
  }

  // Summary calculations
  const totalHours = myEntries.reduce((acc, curr) => acc + (Number(curr.hours) || 0), 0);
  const billableHours = myEntries.filter(e => e.is_billable).reduce((acc, curr) => acc + (Number(curr.hours) || 0), 0);
  const approvedHours = myEntries.filter(e => e.status === "approved").reduce((acc, curr) => acc + (Number(curr.hours) || 0), 0);

  // Log Time Modal state
  const [showLogModal, setShowLogModal] = useState(false);

  // Weekly calendar bar: the current week, from the company's first day (package 23).
  const weekStartDay = user?.locale?.week_start_day ?? 1;
  const currentWeekDays = useMemo(() => {
    const now = new Date();
    const first = weekStartOf(now, weekStartDay);

    const days = [];
    const isoNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    for (let i = 0; i < 7; i++) {
      const d = new Date(first);
      d.setDate(first.getDate() + i);
      const dayNames = isoNames.slice(weekStartDay - 1).concat(isoNames.slice(0, weekStartDay - 1));
      const iso = d.toISOString().slice(0, 10);
      const isToday = iso === now.toISOString().slice(0, 10);
      days.push({
        name: dayNames[i],
        iso,
        dayNum: d.getDate(),
        month: d.toLocaleString("default", { month: "short" }),
        isToday,
      });
    }
    return days;
  }, [weekStartDay]);

  // Compute daily hours mapped to dates
  const dailyHoursMap = useMemo(() => {
    const map: Record<string, number> = {};
    for (const e of myEntries) {
      if (e.date) {
        map[e.date] = (map[e.date] || 0) + (Number(e.hours) || 0);
      }
    }
    return map;
    // My own entries only: this strip sits under "My Time Logs", and the KPI
    // tiles above it count myEntries too, so counting the team here made the
    // two disagree for HR and managers.
  }, [myEntries]);

  const thisWeekTotalHours = useMemo(() => {
    return currentWeekDays.reduce((acc, d) => acc + (dailyHoursMap[d.iso] || 0), 0);
  }, [currentWeekDays, dailyHoursMap]);

  function projectName(entry: TimeEntry): string {
    return entry.project_name || projects.find((p) => p.id === entry.project_id)?.name || entry.project_id;
  }

  function overtimeBadge(entry: TimeEntry) {
    return isWeeklyOvertime(entry) ? (
      <span className="badge badge-warning ml-1" title="Approved hours exceed 40h in this calendar week">
        Overtime
      </span>
    ) : null;
  }

  const myColumns: DataTableColumn<TimeEntry>[] = [
    { key: "date", header: "Date", render: (entry) => <span className="font-medium">{formatDate(entry.date)}</span> },
    {
      key: "hours",
      header: "Hours",
      render: (entry) => (
        <>
          <span className="font-semibold">{entry.hours} hrs</span>
          {overtimeBadge(entry)}
        </>
      ),
    },
    {
      key: "billable",
      header: "Billing",
      render: (entry) => (
        <span className={`badge ${entry.is_billable ? "badge-success" : "badge-muted"}`}>
          {entry.is_billable ? "● Billable" : "○ Non-billable"}
        </span>
      ),
    },
    {
      key: "project",
      header: "Project & Task",
      render: (entry) => (
        <>
          <div className="font-medium">{projectName(entry)}</div>
          {entry.task_title && <div className="text-xs text-muted">{entry.task_title}</div>}
        </>
      ),
    },
    {
      key: "description",
      header: "Work Deliverable & Notes",
      render: (entry) => <span className="whitespace-normal break-words">{entry.description || "—"}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (entry) => (
        <span className="row gap-1">
          <span className={`badge ${statusBadges[entry.status] || "badge-muted"}`}>{entry.status}</span>
          {entry.is_overtime && <span className="badge badge-warning">Overtime</span>}
        </span>
      ),
    },
    {
      key: "actions",
      header: "",
      render: (entry) => (
        <div onClick={(evt) => evt.stopPropagation()}>
        {isManagerOrAdmin && (
          <div style={{ position: "relative", textAlign: "right" }}>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              style={{ padding: "0.2rem 0.5rem" }}
              onClick={(evt) => {
                evt.stopPropagation();
                setActionMenuOpen(actionMenuOpen === entry.id ? null : entry.id);
              }}
            >
              •••
            </button>
            {actionMenuOpen === entry.id && (
              <div
                style={{
                  position: "absolute",
                  right: 0,
                  top: "100%",
                  background: "#ffffff",
                  border: "1px solid var(--color-border, #e2e8f0)",
                  borderRadius: "8px",
                  boxShadow: "0 4px 6px -1px rgba(0, 0, 0, 0.1)",
                  zIndex: 50,
                  minWidth: "200px",
                  padding: "6px 0",
                  textAlign: "left"
                }}
                onMouseLeave={() => setActionMenuOpen(null)}
              >
                <button
                  type="button"
                  style={{ width: "100%", textAlign: "left", padding: "8px 14px", border: "none", background: "transparent", fontSize: "0.84rem", fontWeight: 500, color: "#334155", cursor: "pointer", display: "flex", alignItems: "center", gap: "8px" }}
                  onClick={(evt) => {
                    evt.stopPropagation();
                    setDrawerEntry(entry);
                    setActionMenuOpen(null);
                  }}
                >
                  <span>🔍</span> <span>View Audit History</span>
                </button>
                <button
                  type="button"
                  style={{ width: "100%", textAlign: "left", padding: "8px 14px", border: "none", background: "transparent", fontSize: "0.84rem", fontWeight: 500, color: "#334155", cursor: "pointer", display: "flex", alignItems: "center", gap: "8px" }}
                  onClick={(evt) => { evt.stopPropagation(); setDrawerEntry(entry); setActionMenuOpen(null); }}
                >
                  <span>✏️</span> <span>Admin Override</span>
                </button>
                <div style={{ height: "1px", background: "#e2e8f0", margin: "4px 0" }} />
                <button
                  type="button"
                  style={{ width: "100%", textAlign: "left", padding: "8px 14px", border: "none", background: "transparent", fontSize: "0.84rem", fontWeight: 500, color: "#dc2626", cursor: "pointer", display: "flex", alignItems: "center", gap: "8px" }}
                  onClick={(evt) => { evt.stopPropagation(); setRejectTarget(entry); setActionMenuOpen(null); }}
                >
                  <span>❌</span> <span>Reject with Note</span>
                </button>
              </div>
            )}
          </div>
        )}
        </div>
      ),
    },
  ];
  const myList = useListView({ entity: "time_entries", columns: myColumns, rows: myEntries, rowKey: (e: TimeEntry) => e.id });

  const teamColumns: DataTableColumn<TimeEntry>[] = [
    {
      key: "employee",
      header: "Employee",
      render: (entry) => {
        const emp = employeeMap.get(entry.employee_id);
        const empName = entry.employee_name || (emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : "Team Member");
        const empCode = entry.employee_code || emp?.employee_code || null;
        return (
          <>
            <div className="font-semibold">{empName}</div>
            <div className="text-xs text-muted">
              {emp?.position || "Staff"}
              {empCode ? ` · ${empCode}` : ""}
            </div>
          </>
        );
      },
    },
    { key: "date", header: "Date", render: (entry) => <span className="font-medium">{formatDate(entry.date)}</span> },
    {
      key: "hours",
      header: "Hours",
      render: (entry) => (
        <>
          <span className="font-semibold">{entry.hours} hrs</span>
          {overtimeBadge(entry)}
        </>
      ),
    },
    {
      key: "billable",
      header: "Billable",
      render: (entry) =>
        entry.is_billable ? <span className="badge badge-success">Billable</span> : <span className="badge badge-muted">Non-billable</span>,
    },
    {
      key: "project",
      header: "Project / Task",
      render: (entry) => (
        <>
          <div className="font-medium">{projectName(entry)}</div>
          {entry.task_title && <div className="text-xs text-muted">{entry.task_title}</div>}
        </>
      ),
    },
    {
      key: "description",
      header: "Description",
      render: (entry) => <span className="whitespace-normal break-words">{entry.description || "—"}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (entry) => (
        <span className="row gap-1">
          <span className={`badge ${statusBadges[entry.status] || "badge-muted"}`}>{entry.status}</span>
          {entry.is_overtime && <span className="badge badge-warning">Overtime</span>}
        </span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (entry) =>
        entry.status === "submitted" ? (
          <div className="row-end gap-1" onClick={(evt) => evt.stopPropagation()}>
            <button
              type="button"
              className="btn btn-xs btn-success"
              disabled={actionBusy[entry.id]}
              title="Direct Approve"
              onClick={() => handleApproveReject(entry.id, "approved")}
            >
              {actionBusy[entry.id] ? "⏳" : "✓ Approve"}
            </button>
            <button
              type="button"
              className="btn btn-xs btn-danger"
              disabled={actionBusy[entry.id]}
              title="Direct Reject (Prompt reason)"
              onClick={() => {
                setRejectTarget(entry);
                setRejectReason("");
              }}
            >
              ✕ Reject
            </button>
          </div>
        ) : (
          <span className="text-xs text-muted">—</span>
        ),
    },
  ];
  const teamList = useListView({ entity: "timesheets", columns: teamColumns, rows: teamEntries, rowKey: (e: TimeEntry) => e.id });

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "var(--space-4)" }}>
        <div style={{ display: "flex", gap: "10px" }}>
{canLog && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setShowLogModal(true)}
            style={{ fontWeight: 600, display: "flex", alignItems: "center", gap: "6px" }}
          >
            <span>+</span>
            <span>Log Time Worked</span>
          </button>
          )}
        </div>
      </div>

      {/* KPI Stats Overview */}
      <div className="stat-grid mb-6">
        <div className="card">
          <div className="stat-label">Total Logged</div>
          <div className="stat-value">{totalHours.toFixed(1)} hrs</div>
        </div>
        <div className="card">
          <div className="stat-label">Billable Hours</div>
          <div className="stat-value" style={{ color: "var(--color-primary)" }}>{billableHours.toFixed(1)} hrs</div>
        </div>
        <div className="card">
          <div className="stat-label">Approved Hours</div>
          <div className="stat-value" style={{ color: "var(--color-success)" }}>{approvedHours.toFixed(1)} hrs</div>
        </div>
        <div className="card">
          <div className="stat-label">{isManagerOrAdmin ? "Pending Approval" : "My Pending Submissions"}</div>
          <div className="stat-value" style={{ color: pendingEntries.length > 0 ? "var(--color-warning-text)" : "inherit" }}>
            {pendingEntries.length} entries
          </div>
        </div>
      </div>

      {/* Navigation Tab Bar (only if manager/admin has multiple tabs) */}
      {isManagerOrAdmin && (
        <div className="tab-bar">
          <button
            type="button"
            className={`tab-item ${activeTab === "log" ? "active" : ""}`}
            onClick={() => setActiveTab("log")}
          >
            <span>⏱️ My Time Logs</span>
          </button>
          <button
            type="button"
            className={`tab-item ${activeTab === "approval" ? "active" : ""}`}
            onClick={() => setActiveTab("approval")}
          >
            <span>📋 Approvals Queue</span>
            {pendingEntries.length > 0 && (
              <span className="badge badge-warning">{pendingEntries.length}</span>
            )}
          </button>
        </div>
      )}

      {/* TAB 1: TIME LOG HISTORY & WEEKLY BAR */}
      {activeTab === "log" && (
        <div className="stack" style={{ gap: "20px" }}>
          {/* Weekly Calendar Strip (Zoho Projects / Harvest style) */}
          <div className="card" style={{ padding: "16px 20px", background: "#ffffff", border: "1px solid var(--color-border)", borderRadius: "10px" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "12px" }}>
              <span style={{ fontSize: "13px", fontWeight: 700, color: "#1e293b", textTransform: "uppercase", letterSpacing: "0.03em" }}>
                📅 Current Week Hours ({thisWeekTotalHours.toFixed(1)} hrs logged)
              </span>
              <span style={{ fontSize: "12px", color: "#64748b" }}>
                Target: 40h standard workweek
              </span>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: "10px" }}>
              {currentWeekDays.map((d) => {
                const dayHours = dailyHoursMap[d.iso] || 0;
                const hasHours = dayHours > 0;
                return (
                  <div
                    key={d.iso}
                    style={{
                      padding: "10px 8px",
                      borderRadius: "8px",
                      border: d.isToday ? "2px solid #3b82f6" : "1px solid #e2e8f0",
                      background: d.isToday ? "#eff6ff" : hasHours ? "#f8fafc" : "#ffffff",
                      textAlign: "center",
                    }}
                  >
                    <div style={{ fontSize: "11px", fontWeight: 600, color: d.isToday ? "#2563eb" : "#64748b" }}>
                      {d.name}
                    </div>
                    <div style={{ fontSize: "15px", fontWeight: 700, color: "#0f172a", margin: "2px 0" }}>
                      {d.dayNum}
                    </div>
                    <div
                      style={{
                        fontSize: "12px",
                        fontWeight: 700,
                        color: hasHours ? "#16a34a" : "#94a3b8",
                        background: hasHours ? "#dcfce7" : "transparent",
                        borderRadius: "4px",
                        padding: "2px 4px",
                        display: "inline-block",
                      }}
                    >
                      {hasHours ? `${dayHours.toFixed(1)}h` : "—"}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Full-width Log History Table */}
          <div className="card" style={{ padding: 0, overflow: "hidden", borderRadius: "10px", border: "1px solid var(--color-border)" }}>
            <div className="p-4 border-b row-between align-center" style={{ background: "#f8fafc" }}>
              <div>
                <h3 className="mb-0" style={{ fontSize: "1rem", color: "#0f172a" }}>My Submitted Time Logs</h3>
                <span className="text-xs text-muted">Complete audit of recorded and approved hours across projects (click row to inspect)</span>
              </div>
              <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                <span className="badge badge-muted">{myEntries.length} entries</span>
{canLog && (
                <button
                  type="button"
                  className="btn btn-sm btn-outline"
                  onClick={() => setShowLogModal(true)}
                  style={{ fontSize: "12px" }}
                >
                  + Log Time
                </button>
                )}
              </div>
            </div>

            <div className="p-4">
              {loading ? (
                <div className="empty-state">Loading logs...</div>
              ) : (
                <>
                  <ListHeader list={myList} />
                  <DataTable
                    columns={myList.columns}
                    rows={myList.rows}
                    rowKey={(e: TimeEntry) => e.id}
                    layout={myList.layout}
                    onResize={myList.setWidth}
                    onRowClick={setDrawerEntry}
                    emptyTitle="No time entries recorded yet."
                    emptyAction={
                      canLog ? (
                        <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowLogModal(true)}>
                          Log your first time entry
                        </button>
                      ) : undefined
                    }
                  />
                </>
              )}
            </div>
          </div>

          {/* Time Entry Form Modal */}
          {showLogModal && (
            <div
              style={{
                position: "fixed",
                inset: 0,
                background: "rgba(15, 23, 42, 0.6)",
                backdropFilter: "blur(4px)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                zIndex: 1050,
              }}
            >
              <div
                className="card"
                style={{
                  width: "100%",
                  maxWidth: "520px",
                  padding: "24px",
                  background: "#ffffff",
                  borderRadius: "14px",
                  boxShadow: "0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04)",
                  maxHeight: "90vh",
                  overflowY: "auto",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "16px" }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: "17px", color: "#0f172a" }}>Log Time Worked</h3>
                    <p style={{ margin: "2px 0 0 0", fontSize: "12px", color: "#64748b" }}>Record hours spent on assigned projects and tasks</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowLogModal(false)}
                    style={{ background: "none", border: "none", fontSize: "20px", cursor: "pointer", color: "#94a3b8" }}
                  >
                    ×
                  </button>
                </div>

                {/* Quick Actions & 3 Modes Switcher */}
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                  <button
                    type="button"
                    className="btn btn-xs btn-outline"
                    style={{ fontSize: "0.75rem", padding: "3px 8px" }}
                    onClick={() => {
                      if (myEntries.length > 0) {
                        const last = myEntries[0];
                        setSelectedProjectId(last.project_id);
                        setSelectedTaskId(last.task_id || "");
                        setHours(last.hours ? String(last.hours) : "4");
                        setDescription(last.description || "Recurring project sprint work");
                        setIsBillable(last.is_billable);
                        notify("Copied previous time entry details!", "info");
                      } else {
                        notify("No previous entries found to copy.", "warning");
                      }
                    }}
                    title="Copy details from your recent timesheet entry"
                  >
                    📋 Copy Recent Entry
                  </button>
                </div>

                {/* 3 Modes Switcher (Zoho Projects / ClickUp style) */}
                <div style={{ display: "flex", gap: "6px", background: "#f1f5f9", padding: "4px", borderRadius: "6px", marginBottom: "1rem" }}>
                  <button
                    type="button"
                    style={{
                      flex: 1,
                      padding: "6px 4px",
                      fontSize: "11px",
                      fontWeight: 600,
                      border: "none",
                      borderRadius: "4px",
                      cursor: "pointer",
                      background: timeInputMode === "duration" ? "#fff" : "transparent",
                      color: timeInputMode === "duration" ? "#2563eb" : "#64748b",
                      boxShadow: timeInputMode === "duration" ? "0 1px 3px rgba(0,0,0,0.1)" : "none",
                    }}
                    onClick={() => setTimeInputMode("duration")}
                  >
                    🔢 Duration
                  </button>
                  <button
                    type="button"
                    style={{
                      flex: 1,
                      padding: "6px 4px",
                      fontSize: "11px",
                      fontWeight: 600,
                      border: "none",
                      borderRadius: "4px",
                      cursor: "pointer",
                      background: timeInputMode === "range" ? "#fff" : "transparent",
                      color: timeInputMode === "range" ? "#2563eb" : "#64748b",
                      boxShadow: timeInputMode === "range" ? "0 1px 3px rgba(0,0,0,0.1)" : "none",
                    }}
                    onClick={() => {
                      setTimeInputMode("range");
                      setHours("7.00");
                    }}
                  >
                    🕒 Start / End
                  </button>
                  <button
                    type="button"
                    style={{
                      flex: 1,
                      padding: "6px 4px",
                      fontSize: "11px",
                      fontWeight: 600,
                      border: "none",
                      borderRadius: "4px",
                      cursor: "pointer",
                      background: timeInputMode === "stopwatch" ? "#fff" : "transparent",
                      color: timeInputMode === "stopwatch" ? "#2563eb" : "#64748b",
                      boxShadow: timeInputMode === "stopwatch" ? "0 1px 3px rgba(0,0,0,0.1)" : "none",
                    }}
                    onClick={() => {
                      setTimeInputMode("stopwatch");
                      if (activeTimer) {
                        setHours((elapsedSeconds / 3600).toFixed(2));
                      }
                    }}
                  >
                    ⏱️ Live Stopwatch
                  </button>
                </div>

                <form onSubmit={async (e) => {
                  await handleLogTime(e);
                  setShowLogModal(false);
                }} className="stack" style={{ gap: "var(--space-3)" }}>
                  <div className="field">
                    <label>Select Project *</label>
                    <select
                      value={selectedProjectId}
                      onChange={(e) => setSelectedProjectId(e.target.value)}
                      required
                    >
                      <option value="">-- Choose Project --</option>
                      {projects.map((p) => (
                        <option key={p.id} value={p.id}>{p.code} — {p.name}</option>
                      ))}
                    </select>
                  </div>

                  <div className="field">
                    <label>Select Task (Optional)</label>
                    <select
                      value={selectedTaskId}
                      onChange={(e) => setSelectedTaskId(e.target.value)}
                      disabled={!selectedProjectId}
                    >
                      <option value="">-- No specific task (General work / Meeting) --</option>
                      {isManagerOrAdmin ? (
                        <>
                          <optgroup label="My Tasks">
                            {tasks
                              .filter((t) => user?.employee?.id && t.assigned_to === user.employee.id)
                              .map((t) => (
                                <option key={t.id} value={t.id}>
                                  {t.title} ({t.status.toUpperCase()})
                                </option>
                              ))}
                          </optgroup>
                          <optgroup label="Team Member Tasks">
                            {tasks
                              .filter((t) => !user?.employee?.id || t.assigned_to !== user.employee.id)
                              .map((t) => (
                                <option key={t.id} value={t.id}>
                                  {t.title} — {t.assigned_to_name || "Unassigned"} ({t.status.toUpperCase()})
                                </option>
                              ))}
                          </optgroup>
                        </>
                      ) : (
                        tasks
                          .filter((t) => user?.employee?.id && t.assigned_to === user.employee.id)
                          .map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.title} ({t.status.toUpperCase()})
                            </option>
                          ))
                      )}
                    </select>
                  </div>

                  <div className="field">
                    <label>Date *</label>
                    <input
                      type="date"
                      value={logDate}
                      onChange={(e) => setLogDate(e.target.value)}
                      required
                    />
                  </div>

                  {/* Mode 1: Duration input */}
                  {timeInputMode === "duration" && (
                    <div className="field">
                      <label>Hours Worked *</label>
                      <input
                        type="number"
                        step="0.01"
                        min="0.01"
                        max="24"
                        placeholder="e.g. 7.5"
                        value={hours}
                        onChange={(e) => setHours(e.target.value)}
                        required
                      />
                    </div>
                  )}

                  {/* Mode 2: Start / End Range */}
                  {timeInputMode === "range" && (
                    <div className="card" style={{ background: "#f8fafc", padding: "10px", border: "1px dashed #cbd5e1" }}>
                      <div className="row" style={{ gap: "8px" }}>
                        <div className="field" style={{ flex: 1 }}>
                          <label style={{ fontSize: "11px" }}>Start Time</label>
                          <input
                            type="time"
                            value={startTime}
                            onChange={(e) => {
                              setStartTime(e.target.value);
                              const [sh, sm] = e.target.value.split(":").map(Number);
                              const [eh, em] = endTime.split(":").map(Number);
                              const startM = sh * 60 + sm;
                              const endM = eh * 60 + em;
                              const breakM = parseInt(breakMinutes) || 0;
                              const diff = Math.max(0, (endM - startM - breakM) / 60);
                              setHours(diff.toFixed(2));
                            }}
                          />
                        </div>
                        <div className="field" style={{ flex: 1 }}>
                          <label style={{ fontSize: "11px" }}>End Time</label>
                          <input
                            type="time"
                            value={endTime}
                            onChange={(e) => {
                              setEndTime(e.target.value);
                              const [sh, sm] = startTime.split(":").map(Number);
                              const [eh, em] = e.target.value.split(":").map(Number);
                              const startM = sh * 60 + sm;
                              const endM = eh * 60 + em;
                              const breakM = parseInt(breakMinutes) || 0;
                              const diff = Math.max(0, (endM - startM - breakM) / 60);
                              setHours(diff.toFixed(2));
                            }}
                          />
                        </div>
                      </div>
                      <div className="row mt-2" style={{ gap: "8px", alignItems: "center" }}>
                        <div className="field" style={{ flex: 1 }}>
                          <label style={{ fontSize: "11px" }}>Unpaid Break (mins)</label>
                          <input
                            type="number"
                            min="0"
                            step="5"
                            value={breakMinutes}
                            onChange={(e) => {
                              setBreakMinutes(e.target.value);
                              const [sh, sm] = startTime.split(":").map(Number);
                              const [eh, em] = endTime.split(":").map(Number);
                              const startM = sh * 60 + sm;
                              const endM = eh * 60 + em;
                              const breakM = parseInt(e.target.value) || 0;
                              const diff = Math.max(0, (endM - startM - breakM) / 60);
                              setHours(diff.toFixed(2));
                            }}
                          />
                        </div>
                        <div style={{ flex: 1, textAlign: "right", alignSelf: "flex-end", paddingBottom: "8px" }}>
                          <span style={{ fontSize: "11px", color: "#64748b" }}>Calculated: </span>
                          <strong style={{ fontSize: "14px", color: "#2563eb" }}>{hours || "0.00"} hrs</strong>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Mode 3: Live Stopwatch */}
                  {timeInputMode === "stopwatch" && (
                    <div className="card" style={{ background: "#0f172a", color: "#fff", padding: "14px", border: "1px solid #1e293b", textAlign: "center", borderRadius: "8px" }}>
                      <div style={{ fontSize: "22px", fontWeight: "bold", fontFamily: "monospace", color: "#34d399", marginBottom: "8px" }}>
                        ⏱️ {formatTime(elapsedSeconds)}
                      </div>
                      <div style={{ display: "flex", gap: "8px", justifyContent: "center", marginBottom: "8px" }}>
                        {activeTimer ? (
                          <button
                            type="button"
                            className="btn btn-xs btn-danger"
                            onClick={() => {
                              const stopped = stopTimer();
                              if (stopped) {
                                const hrs = Math.max(0.1, +(elapsedSeconds / 3600).toFixed(2));
                                setHours(hrs.toString());
                                setTimeInputMode("duration");
                              }
                            }}
                          >
                            ⏹ Stop & Use {Math.max(0.1, +(elapsedSeconds / 3600).toFixed(2))}h
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-xs btn-primary"
                            disabled={!selectedProjectId}
                            onClick={() => {
                              if (!selectedProjectId) {
                                notify("Select a project first before starting timer", "warning");
                                return;
                              }
                              const proj = projects.find(p => p.id === selectedProjectId);
                              const task = tasks.find(t => t.id === selectedTaskId);
                              startTimer({
                                id: selectedTaskId || "general",
                                title: task ? task.title : (proj ? `${proj.name} Work` : "Work"),
                                projectId: selectedProjectId,
                                projectName: proj?.name,
                              });
                            }}
                          >
                            ▶ Start Timer Now
                          </button>
                        )}
                      </div>
                      <div style={{ fontSize: "11px", color: "#94a3b8" }}>
                        Hours: <b>{hours || "0.00"} hrs</b>
                      </div>
                    </div>
                  )}

                  <div className="row" style={{ gap: "var(--space-2)", margin: "var(--space-1) 0" }}>
                    <input
                      type="checkbox"
                      id="billable"
                      checked={isBillable}
                      onChange={(e) => setIsBillable(e.target.checked)}
                      style={{ width: "16px", height: "16px", cursor: "pointer" }}
                    />
                    <label htmlFor="billable" style={{ cursor: "pointer", fontSize: "var(--text-sm)", userSelect: "none" }}>
                      Billable Hours
                    </label>
                  </div>

                  <div className="field">
                    <label>Work Description</label>
                    <textarea
                      rows={3}
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="Summary of deliverables, tasks, or meetings performed..."
                    />
                  </div>

                  <div style={{ display: "flex", justifyContent: "flex-end", gap: "10px", marginTop: "12px" }}>
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => setShowLogModal(false)}
                      disabled={submitting}
                    >
                      Cancel
                    </button>
                    <button type="submit" className="btn btn-primary" disabled={submitting}>
                      {submitting ? "Submitting..." : "Submit Time Entry"}
                    </button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: APPROVALS QUEUE */}
      {activeTab === "approval" && isManagerOrAdmin && (
        <div className="stack">
          <div className="row-between">
            <div>
              <h3 className="mb-0">Manager Approval Queue</h3>
              <span className="text-xs text-muted">Review, inspect logged work, or take action right inside the timesheet module</span>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
              <span className="text-xs text-muted">{pendingEntries.length} pending requests</span>
            </div>
          </div>

          <ListHeader list={teamList} />
          <BulkActionsBar
            list={teamList}
            noun={{ one: "entry", many: "entries" }}
            actions={[
              {
                id: "approve",
                label: "Approve",
                permission: { key: "projects.time_entries", level: "operate", scope: "team" },
                confirm: (n) => `Approve ${n} selected ${n === 1 ? "entry" : "entries"}? Only submitted entries are approved.`,
                run: handleBulkApprove,
              },
            ]}
          />
          <DataTable
            columns={teamList.columns}
            rows={teamList.rows}
            rowKey={(e: TimeEntry) => e.id}
            layout={teamList.layout}
            onResize={teamList.setWidth}
            selection={teamList.selection}
            selectLabel={(e: TimeEntry) => `Select ${e.employee_name || "entry"} ${e.date}`}
            onRowClick={setDrawerEntry}
            emptyTitle="No timesheet entries found."
          />
        </div>
      )}

      {/* Reject Reason Modal */}
      {rejectTarget && (
        <div className="modal-backdrop" onClick={() => { setRejectTarget(null); setRejectReason(""); }}>
          <div className="modal" style={{ maxWidth: "480px", width: "100%" }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3 style={{ margin: 0 }}>Reject Time Entry</h3>
              <button type="button" className="modal-close-btn" onClick={() => { setRejectTarget(null); setRejectReason(""); }}>✕</button>
            </div>
            <div className="modal-body stack gap-3">
              <div className="p-3 bg-muted rounded border" style={{ fontSize: "0.875rem" }}>
                <div><span className="text-muted text-xs">Employee</span></div>
                <strong>{rejectTarget.employee_name || "Team Member"}</strong>
                <div style={{ marginTop: "4px" }}><span className="text-muted text-xs">Date · Hours</span></div>
                <span>{formatDate(rejectTarget.date)} &nbsp;·&nbsp; {rejectTarget.hours} hrs</span>
                {rejectTarget.description && (
                  <><div style={{ marginTop: "4px" }}><span className="text-muted text-xs">Description</span></div>
                  <p style={{ margin: 0 }}>{rejectTarget.description}</p></>
                )}
              </div>
              <div className="field">
                <label>Rejection Reason <span style={{ color: "#dc2626" }}>*</span></label>
                <textarea
                  rows={3}
                  autoFocus
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="Explain why this time entry is being rejected (e.g. Work description too vague, exceeded budgeted hours)..."
                />
              </div>
            </div>
            <div className="modal-footer" style={{ gap: "8px" }}>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => { setRejectTarget(null); setRejectReason(""); }}
                disabled={rejectBusy}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                disabled={rejectBusy || !rejectReason.trim()}
                onClick={async () => {
                  if (!rejectReason.trim()) return;
                  setRejectBusy(true);
                  try {
                    await handleApproveReject(rejectTarget.id, "rejected", rejectReason.trim());
                    setRejectTarget(null);
                    setRejectReason("");
                  } finally {
                    setRejectBusy(false);
                  }
                }}
              >
                {rejectBusy ? "Rejecting…" : "❌ Confirm Reject"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Slide-out Inspection Drawer */}
      {drawerEntry && (() => {
        const emp = employeeMap.get(drawerEntry.employee_id);
        const empName = drawerEntry.employee_name || (emp ? `${emp.first_name} ${emp.last_name || ""}`.trim() : "Team Member");
        const empRole = emp?.position || "Employee";
        const empCode = drawerEntry.employee_code || emp?.employee_code;
        const initials = empName.split(" ").map((n) => n[0]).filter(Boolean).slice(0, 2).join("").toUpperCase();
        const proj = projects.find(p => p.id === drawerEntry.project_id);
        const projName = drawerEntry.project_name || proj?.name || drawerEntry.project_id;
        const taskTitle = drawerEntry.task_title || (drawerEntry.task_id ? tasks.find(t => t.id === drawerEntry.task_id)?.title || drawerEntry.task_id : "General Project Work");
        const isOT = isWeeklyOvertime(drawerEntry);
        const isPending = drawerEntry.status === "draft" || drawerEntry.status === "submitted";

        return (
          <>
            {/* Backdrop */}
            <div
              style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.35)", zIndex: 199, backdropFilter: "blur(2px)" }}
              onClick={() => setDrawerEntry(null)}
            />
            {/* Drawer panel */}
            <div
              style={{
                position: "fixed",
                top: 0,
                right: 0,
                bottom: 0,
                width: "480px",
                maxWidth: "95vw",
                background: "var(--color-surface, #fff)",
                boxShadow: "-4px 0 24px rgba(0,0,0,0.18)",
                zIndex: 200,
                display: "flex",
                flexDirection: "column",
              }}
            >
              {/* Drawer Header with Employee Avatar, Name, Role */}
              <div
                style={{
                  padding: "18px 20px",
                  borderBottom: "1px solid var(--color-border, #e5e7eb)",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  background: "var(--color-bg, #f8fafc)"
                }}
              >
                <div style={{ display: "flex", gap: "12px", alignItems: "center" }}>
                  <div
                    style={{
                      width: "44px",
                      height: "44px",
                      borderRadius: "50%",
                      background: "linear-gradient(135deg, #3b82f6 0%, #1d4ed8 100%)",
                      color: "#fff",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontWeight: 700,
                      fontSize: "1rem",
                      boxShadow: "0 2px 4px rgba(0,0,0,0.1)"
                    }}
                  >
                    {initials || "EM"}
                  </div>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: "1.05rem", color: "var(--color-text, #0f172a)" }}>{empName}</div>
                    <div className="text-xs text-muted">
                      {empRole} {empCode ? `· ${empCode}` : ""}
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  className="modal-close-btn"
                  onClick={() => setDrawerEntry(null)}
                  title="Close inspection drawer"
                >
                  ✕
                </button>
              </div>

              {/* Drawer Body: Audited details */}
              <div style={{ flex: 1, overflowY: "auto", padding: "20px" }}>
                {/* Rejection Alert if rejected */}
                {drawerEntry.status === "rejected" && drawerEntry.rejection_reason && (
                  <div
                    style={{
                      background: "#fef2f2",
                      border: "1px solid #fecaca",
                      borderRadius: "6px",
                      padding: "12px 14px",
                      marginBottom: "16px",
                      color: "#991b1b"
                    }}
                  >
                    <div style={{ fontWeight: 700, fontSize: "0.85rem", marginBottom: "4px" }}>⚠️ Rejection Reason</div>
                    <div style={{ fontSize: "0.85rem", lineHeight: 1.5 }}>{drawerEntry.rejection_reason}</div>
                  </div>
                )}

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px", marginBottom: "16px" }}>
                  <div className="card" style={{ padding: "10px 14px", margin: 0, background: "var(--color-bg, #f8fafc)" }}>
                    <div className="text-xs text-muted">Status</div>
                    <div style={{ marginTop: "4px" }}>
                      <span className={`badge ${statusBadges[drawerEntry.status] || "badge-muted"}`}>
                        {drawerEntry.status}
                      </span>
                    </div>
                  </div>
                  <div className="card" style={{ padding: "10px 14px", margin: 0, background: "var(--color-bg, #f8fafc)" }}>
                    <div className="text-xs text-muted">Billing Category</div>
                    <div style={{ marginTop: "4px" }}>
                      {drawerEntry.is_billable ? (
                        <span className="badge badge-success">Billable</span>
                      ) : (
                        <span className="badge badge-muted">Non-billable</span>
                      )}
                    </div>
                  </div>
                </div>

                <dl style={{ display: "grid", gridTemplateColumns: "130px 1fr", gap: "12px 10px", fontSize: "0.875rem" }}>
                  <dt className="text-muted">Date Logged</dt>
                  <dd className="font-semibold">{formatDate(drawerEntry.date)}</dd>

                  <dt className="text-muted">Hours</dt>
                  <dd className="font-semibold">
                    {drawerEntry.hours} hrs
                    {isOT && (
                      <span
                        className="badge"
                        style={{ marginLeft: "8px", background: "#fef3c7", color: "#b45309", fontSize: "10px", padding: "1px 6px" }}
                      >
                        Overtime (&gt;40h/wk)
                      </span>
                    )}
                  </dd>

                  <dt className="text-muted">Project</dt>
                  <dd>
                    <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                      <span className="font-semibold">{projName}</span>
                      {drawerEntry.project_id && (
                        <a
                          href={`/projects/${drawerEntry.project_id}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          title="Open project in new tab"
                          style={{ color: "var(--color-primary, #2563eb)", textDecoration: "none", fontSize: "12px" }}
                        >
                          ↗
                        </a>
                      )}
                    </div>
                    {drawerEntry.project_code && (
                      <span className="text-xs text-muted">Code: {drawerEntry.project_code}</span>
                    )}
                  </dd>

                  <dt className="text-muted">Task</dt>
                  <dd>
                    <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                      <span>{taskTitle}</span>
                      {drawerEntry.project_id && drawerEntry.task_id && (
                        <a
                          href={`/projects/${drawerEntry.project_id}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          title="Open task in new tab"
                          style={{ color: "var(--color-primary, #2563eb)", textDecoration: "none", fontSize: "12px" }}
                        >
                          ↗
                        </a>
                      )}
                    </div>
                  </dd>

                  <dt className="text-muted" style={{ gridColumn: "1 / -1", paddingTop: "12px", borderTop: "1px solid var(--color-border, #e5e7eb)", marginTop: "4px" }}>
                    Work Notes / Description
                  </dt>
                  <dd style={{ gridColumn: "1 / -1" }}>
                    {drawerEntry.description ? (
                      <div
                        style={{
                          margin: 0,
                          padding: "10px 12px",
                          background: "var(--color-bg, #f8fafc)",
                          borderRadius: "6px",
                          border: "1px solid var(--color-border, #e2e8f0)",
                          lineHeight: 1.6,
                          whiteSpace: "pre-wrap"
                        }}
                      >
                        {drawerEntry.description}
                      </div>
                    ) : (
                      <span className="text-muted">(No work description provided)</span>
                    )}
                  </dd>

                  <dt className="text-muted" style={{ gridColumn: "1 / -1", paddingTop: "14px", borderTop: "1px solid var(--color-border, #e5e7eb)", marginTop: "8px" }}>
                    Activity Audit History
                  </dt>
                  <dd style={{ gridColumn: "1 / -1" }}>
                    <div style={{ fontSize: "0.8rem", color: "var(--color-text-muted, #64748b)", display: "flex", flexDirection: "column", gap: "6px" }}>
                      {drawerEntry.created_at && (
                        <div>📅 Submitted: <b>{formatDateTime(drawerEntry.created_at)}</b></div>
                      )}
                      {drawerEntry.updated_at && drawerEntry.updated_at !== drawerEntry.created_at && (
                        <div>✏️ Last Modified: <b>{formatDateTime(drawerEntry.updated_at)}</b></div>
                      )}
                      {drawerEntry.approved_at && (
                        <div>
                          ✅ Approved at: <b>{formatDateTime(drawerEntry.approved_at)}</b>
                          {drawerEntry.approved_by ? ` (by ${drawerEntry.approved_by})` : ""}
                        </div>
                      )}
                    </div>
                  </dd>
                </dl>
              </div>

              {/* Package 25 (finding 8): the approver decides whether payroll pays it as overtime. */}
              {isManagerOrAdmin && isPending && (
                <label style={{ display: "flex", gap: "8px", alignItems: "center", padding: "12px 20px 0", fontSize: "0.85rem" }}>
                  <input
                    type="checkbox"
                    checked={payAsOvertime}
                    onChange={(e) => setPayAsOvertime(e.target.checked)}
                  />
                  Pay these hours as overtime (at the person&apos;s overtime policy)
                </label>
              )}
              {/* Drawer Footer: Docked Approve (Green) & Reject (Red) Action Buttons */}
              {isManagerOrAdmin && isPending && (
                <div
                  style={{
                    padding: "16px 20px",
                    borderTop: "1px solid var(--color-border, #e5e7eb)",
                    display: "flex",
                    gap: "12px",
                    background: "var(--color-surface, #fff)",
                    boxShadow: "0 -2px 8px rgba(0,0,0,0.05)"
                  }}
                >
                  <button
                    type="button"
                    className="btn btn-success"
                    style={{ flex: 1, padding: "10px", fontWeight: 700 }}
                    disabled={actionBusy[drawerEntry.id]}
                    onClick={() => handleApproveReject(drawerEntry.id, "approved", undefined, payAsOvertime)}
                  >
                    {actionBusy[drawerEntry.id] ? "⏳ Processing…" : "✅ Approve"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    style={{ flex: 1, padding: "10px", fontWeight: 700 }}
                    disabled={actionBusy[drawerEntry.id]}
                    onClick={() => {
                      setRejectTarget(drawerEntry);
                      setRejectReason("");
                    }}
                  >
                    ❌ Reject
                  </button>
                </div>
              )}
            </div>
          </>
        );
      })()}
    </div>
  );
}

