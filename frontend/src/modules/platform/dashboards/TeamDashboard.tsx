import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { listEmployees } from "../../hr/api";
import { listAttendance } from "../../time_leave/api";
import { ManagerDashboard } from "../pages/ManagerDashboard";
import { PendingApprovals, usePendingApprovals } from "../components/PendingApprovals";
import { DashboardGrid, type DashboardCardDef } from "../components/DashboardGrid";
import { formatDate } from "../../../shared/utils/date";
import type { ManagerDashboardData } from "../api";

/**
 * Package UI-03 §3.2: the manager's team, at team or department reach, never the
 * company. Every list here is asked of an endpoint the server scopes to the caller's
 * team; nothing company-wide is requested (tested).
 *
 * "Who is in, who is out today", team goal progress and the team's review state come
 * from the existing team view (ManagerDashboard); approvals are actioned on their
 * cards (Rule A7).
 */
export function TeamDashboard({ data }: { data: ManagerDashboardData | null }) {
  const { user } = useAuth();
  const me = user?.employee?.id ?? null;
  const approvals = usePendingApprovals();

  const cards: DashboardCardDef[] = [
    { id: "approvals", title: "Waiting on you", size: "full", allowed: approvals.offered, render: () => <PendingApprovals /> },
    {
      id: "probation",
      title: "Probation ending in 30 days",
      size: "half",
      allowed: Boolean(me) && canGrant(user, "hr.employees", "view", "team"),
      render: () => <ProbationCard managerId={me!} />,
    },
    {
      id: "attendance_exceptions",
      title: "Attendance exceptions this month",
      size: "half",
      allowed: canGrant(user, "time_leave.attendance", "view", "team"),
      render: () => <AttendanceExceptionsCard />,
    },
    {
      id: "team_today",
      title: "My team",
      size: "full",
      allowed: Boolean(data),
      render: () => <ManagerDashboard data={data!} user={user} />,
    },
  ];
  return <DashboardGrid type="manager" cards={cards} />;
}

const DAY = 86_400_000;
const iso = (d: Date) => d.toISOString().slice(0, 10);

function ProbationCard({ managerId }: { managerId: string }) {
  const q = useQuery({
    queryKey: ["dash", "team-probation", managerId],
    queryFn: () => listEmployees({ reporting_manager_id: managerId, is_active: true, limit: 100 }),
  });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const today = iso(new Date());
  const horizon = iso(new Date(Date.now() + 30 * DAY));
  const due = (q.data?.items ?? [])
    .filter((e) => e.probation_end_date && e.probation_end_date >= today && e.probation_end_date <= horizon)
    .sort((a, b) => (a.probation_end_date! < b.probation_end_date! ? -1 : 1));
  if (due.length === 0) return <p className="text-muted">No probation ends in the next 30 days.</p>;
  return (
    <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
      {due.map((e) => (
        <li key={e.id}>
          {e.first_name} {e.last_name ?? ""} · {formatDate(e.probation_end_date)}
        </li>
      ))}
    </ul>
  );
}

function AttendanceExceptionsCard() {
  const now = new Date();
  const first = iso(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1)));
  const q = useQuery({
    queryKey: ["dash", "team-attendance-exceptions", first],
    queryFn: () => listAttendance({ date_from: first, date_to: iso(now), page: 1, limit: 100 }),
  });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const rows = (q.data?.items ?? []).filter((a) => a.status === "absent" || a.status === "half_day");
  const absent = rows.filter((a) => a.status === "absent").length;
  const half = rows.length - absent;
  return (
    <div style={{ display: "flex", gap: "1.5rem" }}>
      <div>
        <div className="stat-label">Absent days</div>
        <div className="stat-value">{absent}</div>
      </div>
      <div>
        <div className="stat-label">Half days</div>
        <div className="stat-value">{half}</div>
      </div>
    </div>
  );
}
