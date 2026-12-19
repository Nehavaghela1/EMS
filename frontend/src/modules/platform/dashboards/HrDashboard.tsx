import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { getAttritionReport, listClearanceQueue } from "../../hr/api";
import { listPayrollRuns } from "../../payroll/api";
import { PendingApprovals, usePendingApprovals } from "../components/PendingApprovals";
import { DashboardGrid, type DashboardCardDef } from "../components/DashboardGrid";
import { formatDate } from "../../../shared/utils/date";
import type { HrAdminDashboardData } from "../api";

/**
 * Package UI-03 §3.3: the HR process. Each card is drawn only when the person's grant
 * reaches its data (Rule A1): what HR sees is what the owner granted, never the role.
 *
 * Not built, no data for it: "Documents expiring" (employee documents carry no expiry
 * date) and the "joined" half of headcount movement (no endpoint counts joiners over a
 * period; the dashboard payload lists the latest hires only).
 */
export function HrDashboard({ data }: { data: HrAdminDashboardData | null }) {
  const { user } = useAuth();
  const approvals = usePendingApprovals();
  const company = (key: string) => canGrant(user, key, "view", "company");

  const cards: DashboardCardDef[] = [
    { id: "approvals", title: "Open approvals", size: "full", allowed: approvals.offered, render: () => <PendingApprovals limit={12} /> },
    { id: "onboarding", title: "Recently joined", size: "half", allowed: Boolean(data) && company("hr.employees"), render: () => <RecentHires data={data!} /> },
    { id: "offboarding", title: "Offboarding and clearance", size: "half", allowed: company("hr.clearance"), render: () => <ClearanceCard /> },
    { id: "payroll_run", title: "Payroll run", size: "half", allowed: company("payroll.runs"), render: () => <PayrollRunState /> },
    { id: "headcount", title: "Headcount movement (30 days)", size: "half", allowed: Boolean(data) && company("hr.attrition_report"), render: () => <Movement data={data!} /> },
  ];
  return <DashboardGrid type="hr" cards={cards} />;
}

function RecentHires({ data }: { data: HrAdminDashboardData }) {
  if (!data.recent_hires.length) return <p className="text-muted">No recent hires.</p>;
  return (
    <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
      {data.recent_hires.map((e) => (
        <li key={e.id}>
          {e.first_name} {e.last_name ?? ""} · joined {formatDate(e.hire_date)}
        </li>
      ))}
    </ul>
  );
}

function ClearanceCard() {
  const q = useQuery({ queryKey: ["dash", "clearance-queue"], queryFn: () => listClearanceQueue(1) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const rows = q.data?.items ?? [];
  if (!rows.length) return <p className="text-muted">Nobody is leaving.</p>;
  return (
    <>
      <p style={{ margin: "0 0 0.4rem" }}>
        <strong>{q.data?.total ?? rows.length}</strong> in the clearance queue
      </p>
      <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
        {rows.slice(0, 5).map((r) => {
          const open = [!r.it_clearance && "IT", !r.finance_clearance && "Finance", !r.hr_clearance && "HR"].filter(Boolean);
          return (
            <li key={r.id}>
              {r.name} · last day {formatDate(r.last_working_date)}
              {open.length ? ` · waiting on ${open.join(", ")}` : " · cleared"}
            </li>
          );
        })}
      </ul>
    </>
  );
}

export function PayrollRunState() {
  const q = useQuery({ queryKey: ["dash", "payroll-runs"], queryFn: () => listPayrollRuns(undefined, 1, 1) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const run = q.data?.items[0];
  if (!run) return <p className="text-muted">No payroll run yet.</p>;
  return (
    <p style={{ margin: 0 }}>
      {run.month}/{run.year} · <strong>{run.status.replace(/_/g, " ")}</strong>
    </p>
  );
}

const iso = (d: Date) => d.toISOString().slice(0, 10);

function Movement({ data }: { data: HrAdminDashboardData }) {
  const to = new Date();
  const from = new Date(to.getTime() - 30 * 86_400_000);
  const q = useQuery({ queryKey: ["dash", "attrition-30", iso(from)], queryFn: () => getAttritionReport(iso(from), iso(to)) });
  return (
    <div style={{ display: "flex", gap: "1.5rem" }}>
      <div>
        <div className="stat-label">Headcount now</div>
        <div className="stat-value">{data.headcount}</div>
      </div>
      <div>
        <div className="stat-label">Left</div>
        <div className="stat-value">{q.isLoading ? "…" : (q.data?.total ?? 0)}</div>
      </div>
    </div>
  );
}
