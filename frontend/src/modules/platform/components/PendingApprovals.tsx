import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { listLeaves, listAttendance } from "../../time_leave/api";
import { listReimbursements } from "../../payroll/api";
import { listPerformanceGoals } from "../../performance/api";
import { listEmployees } from "../../hr/api";
import { getApprovalInbox } from "../api";
import { formatDate } from "../../../shared/utils/date";
import { ApprovalCard, type ApprovalType } from "./ApprovalCard";

/**
 * Every pending item the signed-in person can decide, as ApprovalCards: leave,
 * attendance corrections, reimbursements, their reports' goals, and the approval
 * engine's inbox (profile changes, raises). Each source is asked only when the
 * person's grant lets them decide it; the server scopes every list (a manager gets
 * their team, HR the company). Their own requests are never offered to them.
 */
interface Item {
  type: ApprovalType;
  id: string;
  employeeId: string | null;
  who?: string;
  summary: string;
  details?: string;
}

const DAY = 86_400_000;
const iso = (d: Date) => d.toISOString().slice(0, 10);

export function usePendingApprovals() {
  const { user } = useAuth();
  const me = user?.employee?.id ?? null;
  const canLeaves = canGrant(user, "time_leave.leaves", "operate", "team");
  const canRegularize = canGrant(user, "time_leave.regularization", "operate", "team");
  const canClaims = canGrant(user, "payroll.reimbursements", "operate", "company");
  const canGoals = canGrant(user, "performance.goals", "operate", "team") && Boolean(me);
  const canInbox = canGrant(user, "platform.approval_inbox", "operate");

  const people = useQuery({
    queryKey: ["approvals", "people"],
    queryFn: () => listEmployees({ limit: 100 }),
    enabled: canLeaves || canRegularize || canClaims,
  });
  const leaves = useQuery({
    queryKey: ["approvals", "leaves"],
    queryFn: () => listLeaves({ status: "pending", page: 1, limit: 20 }),
    enabled: canLeaves,
  });
  const regularizations = useQuery({
    queryKey: ["approvals", "regularizations"],
    queryFn: () => {
      const today = new Date();
      return listAttendance({ date_from: iso(new Date(today.getTime() - 31 * DAY)), date_to: iso(today), page: 1, limit: 100 });
    },
    enabled: canRegularize,
  });
  const claims = useQuery({
    queryKey: ["approvals", "reimbursements"],
    queryFn: () => listReimbursements("pending", 1, 20),
    enabled: canClaims,
  });
  const goals = useQuery({
    queryKey: ["approvals", "goals", me],
    queryFn: async () => {
      const reports = await listEmployees({ reporting_manager_id: me!, limit: 50 });
      const lists = await Promise.all(reports.items.slice(0, 20).map((e) => listPerformanceGoals(e.id)));
      const names = new Map(reports.items.map((e) => [e.id, `${e.first_name} ${e.last_name ?? ""}`.trim()]));
      return lists.flat().filter((g) => g.approval_status === "pending_approval").map((g) => ({ goal: g, who: names.get(g.employee_id) }));
    },
    enabled: canGoals,
  });
  const inbox = useQuery({ queryKey: ["approvals", "inbox"], queryFn: getApprovalInbox, enabled: canInbox });

  const nameOf = new Map((people.data?.items ?? []).map((e) => [e.id, `${e.first_name} ${e.last_name ?? ""}`.trim()]));
  const items: Item[] = [
    ...(leaves.data?.items ?? []).map((l) => ({
      type: "leave" as const,
      id: l.id,
      employeeId: l.employee_id,
      summary: `${formatDate(l.start_date)} to ${formatDate(l.end_date)} · ${l.total_days} day(s)`,
      details: l.reason,
    })),
    ...(regularizations.data?.items ?? [])
      .filter((a) => a.active_regularization?.status === "pending")
      .map((a) => ({
        type: "regularization" as const,
        id: a.active_regularization!.id,
        employeeId: a.employee_id,
        summary: `Correction for ${formatDate(a.date)}`,
        details: a.active_regularization!.reason,
      })),
    ...(claims.data?.items ?? []).map((r) => ({
      type: "reimbursement" as const,
      id: r.id,
      employeeId: r.employee_id,
      summary: `${r.type} · ${r.amount} · ${formatDate(r.expense_date)}`,
      details: r.description,
    })),
    ...(goals.data ?? []).map(({ goal, who }) => ({
      type: "goal" as const,
      id: goal.id,
      employeeId: goal.employee_id,
      who,
      summary: goal.title,
    })),
    ...(inbox.data ?? []).map((r) => ({
      type: "request" as const,
      id: r.id,
      employeeId: r.requester_employee_id,
      who: r.requester_name,
      summary: `${r.form_label}: ${r.summary}`,
      details: `Level ${r.level} of ${r.level_count}`,
    })),
  ].filter((i) => !me || i.employeeId !== me);

  const loading = [leaves, regularizations, claims, goals, inbox].some((q) => q.isLoading);
  const offered = canLeaves || canRegularize || canClaims || canGoals || canInbox;
  return { items, nameOf, loading, offered };
}

export function PendingApprovals({ limit = 8 }: { limit?: number }) {
  const { items, nameOf, loading } = usePendingApprovals();
  if (loading) return <p className="text-muted">Loading approvals…</p>;
  if (items.length === 0) return <p className="text-muted">Nothing is waiting on you.</p>;
  return (
    <div style={{ display: "grid", gap: "0.6rem", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))" }}>
      {items.slice(0, limit).map((i) => (
        <ApprovalCard
          key={`${i.type}-${i.id}`}
          type={i.type}
          id={i.id}
          title={i.who ?? (i.employeeId ? nameOf.get(i.employeeId) : undefined) ?? "An employee"}
          summary={i.summary}
          details={i.details}
        />
      ))}
    </div>
  );
}
