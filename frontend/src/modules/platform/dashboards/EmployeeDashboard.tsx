import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { TodayAttendanceCard } from "../../time_leave/components/TodayAttendanceCard";
import { getAssignedShift, getLeaveBalance, listLeaves } from "../../time_leave/api";
import { listPerformanceGoals } from "../../performance/api";
import { listMyPayslips } from "../../payroll/api";
import { CelebrationsCard } from "../components/CelebrationsCard";
import { DashboardGrid, type DashboardCardDef } from "../components/DashboardGrid";
import { formatDate } from "../../../shared/utils/date";
import { useMoney } from "../../../shared/hooks/useMoney";

/**
 * Package UI-03 §3.1: the employee's own working day, nothing about anyone else.
 * Clock card small with the week's shift beside it, the leave numbers in one row of
 * small tiles, everything else below. Customizable; the arrangement is saved on the
 * server (DashboardGrid). This dashboard IS My Space: it carries no scope switcher.
 *
 * Not built, no data for it: "Team calendar — who is out". An employee's leave grant
 * reaches only their own record, and no endpoint lists colleagues who are out.
 */
export function EmployeeDashboard() {
  const { user } = useAuth();
  const me = user?.employee?.id ?? null;
  const has = (key: string) => Boolean(me) && canGrant(user, key, "view");

  const cards: DashboardCardDef[] = [
    {
      id: "clock",
      title: "Today",
      size: "small",
      allowed: Boolean(me) && canGrant(user, "time_leave.attendance", "operate"),
      render: () => <TodayAttendanceCard showWhenNoEmployee={false} collapsedPunchTrail />,
    },
    { id: "shift", title: "This week's shift", size: "medium", allowed: has("time_leave.shift_assignments"), render: () => <ShiftCard employeeId={me!} /> },
    { id: "leave_balance", title: "Leave balance", size: "full", allowed: has("time_leave.leave_balances"), render: () => <LeaveBalanceRow employeeId={me!} /> },
    { id: "goals", title: "My goals", size: "half", allowed: has("performance.goals"), render: () => <GoalsCard employeeId={me!} /> },
    { id: "requests", title: "My pending requests", size: "half", allowed: has("time_leave.leaves"), render: () => <RequestsCard employeeId={me!} /> },
    { id: "payslip", title: "Latest payslip", size: "half", allowed: has("payroll.payslips"), render: () => <PayslipCard /> },
    { id: "celebrations", title: "Birthdays and anniversaries", size: "half", allowed: has("hr.employees"), render: () => <CelebrationsCard /> },
  ];
  return <DashboardGrid type="employee" cards={cards} />;
}

function ShiftCard({ employeeId }: { employeeId: string }) {
  const q = useQuery({ queryKey: ["dash", "shift", employeeId], queryFn: () => getAssignedShift(employeeId) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!q.data) return <p className="text-muted">No shift assigned.</p>;
  return (
    <p style={{ margin: 0 }}>
      <strong>{q.data.shift.name}</strong> · {q.data.shift.start_time.slice(0, 5)} to {q.data.shift.end_time.slice(0, 5)}
    </p>
  );
}

function LeaveBalanceRow({ employeeId }: { employeeId: string }) {
  const year = new Date().getFullYear();
  const q = useQuery({ queryKey: ["dash", "balance", employeeId, year], queryFn: () => getLeaveBalance(employeeId, year) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!q.data?.length) return <p className="text-muted">No leave types assigned.</p>;
  return (
    <div style={{ display: "flex", gap: "0.6rem", flexWrap: "wrap" }}>
      {q.data.map((b) => (
        <div key={b.leave_type_id} style={{ flex: "1 1 120px", border: "1px solid #e2e8f0", borderRadius: 8, padding: "0.5rem 0.7rem" }}>
          <div className="stat-label">{b.leave_type_name}</div>
          <div className="stat-value" style={{ fontSize: "1.3rem" }}>{b.available}</div>
        </div>
      ))}
    </div>
  );
}

function GoalsCard({ employeeId }: { employeeId: string }) {
  const q = useQuery({ queryKey: ["dash", "goals", employeeId], queryFn: () => listPerformanceGoals(employeeId) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!q.data?.length) return <p className="text-muted">No goals yet.</p>;
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.45rem" }}>
      {q.data.slice(0, 5).map((g) => (
        <li key={g.id}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.85rem" }}>
            <span>{g.title}</span>
            <span>{g.progress ?? 0}%</span>
          </div>
          <div aria-hidden style={{ height: 6, background: "#e2e8f0", borderRadius: 3 }}>
            <div style={{ width: `${Math.min(100, g.progress ?? 0)}%`, height: 6, background: "#2563eb", borderRadius: 3 }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function RequestsCard({ employeeId }: { employeeId: string }) {
  const q = useQuery({
    queryKey: ["dash", "my-pending-leaves", employeeId],
    queryFn: () => listLeaves({ employee_id: employeeId, status: "pending", page: 1, limit: 5 }),
  });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!q.data?.items.length) return <p className="text-muted">Nothing pending.</p>;
  return (
    <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
      {q.data.items.map((l) => (
        <li key={l.id}>
          Leave {formatDate(l.start_date)} to {formatDate(l.end_date)}: waiting for approval
        </li>
      ))}
    </ul>
  );
}

function PayslipCard() {
  const q = useQuery({ queryKey: ["dash", "payslips"], queryFn: listMyPayslips });
  const latest = q.data?.[0];
  const { money } = useMoney(latest?.currency);
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!latest) return <p className="text-muted">No payslip yet.</p>;
  return (
    <p style={{ margin: 0 }}>
      {latest.month && latest.year ? `${latest.month}/${latest.year}` : "Latest"} · net pay <strong>{money(latest.net_salary)}</strong>
    </p>
  );
}
