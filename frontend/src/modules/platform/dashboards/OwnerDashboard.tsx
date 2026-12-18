import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { getAttritionReport } from "../../hr/api";
import { listPayrollRuns, type PayrollRun } from "../../payroll/api";
import { listPerformanceCycles } from "../../performance/api";
import { DashboardGrid, type DashboardCardDef } from "../components/DashboardGrid";
import { PayrollRunState } from "./HrDashboard";
import { useMoney } from "../../../shared/hooks/useMoney";
import type { HrAdminDashboardData } from "../api";

/**
 * Package UI-03 §3.4: the organization across every location and unit. No greeting
 * here (Neha: it belongs on the first page, not the Organization scope).
 *
 * Money is only ever shown as the server computed it (Rule 13): this month's and last
 * month's employer cost side by side, never a difference worked out in the browser.
 *
 * Not built, no data for it: headcount by location and by employment type (the
 * dashboard payload carries the department split only), cycle completion as a
 * percentage (no endpoint reports it; cycle status is shown instead), and open
 * positions (there is no recruitment module).
 */
export function OwnerDashboard({ data }: { data: HrAdminDashboardData | null }) {
  const { user } = useAuth();
  const company = (key: string) => canGrant(user, key, "view", "company");

  const cards: DashboardCardDef[] = [
    { id: "headcount", title: "Headcount by department", size: "half", allowed: Boolean(data) && company("hr.employees"), render: () => <Headcount data={data!} /> },
    { id: "payroll_cost", title: "Payroll cost", size: "half", allowed: company("payroll.runs"), render: () => <PayrollCost /> },
    { id: "payroll_status", title: "Payroll run status", size: "small", allowed: company("payroll.runs"), render: () => <PayrollRunState /> },
    { id: "cycles", title: "Appraisal cycles", size: "medium", allowed: company("performance.cycles"), render: () => <Cycles /> },
    { id: "attrition", title: "Attrition (12 months)", size: "half", allowed: company("hr.attrition_report"), render: () => <Attrition /> },
  ];
  return <DashboardGrid type="owner" cards={cards} />;
}

function Headcount({ data }: { data: HrAdminDashboardData }) {
  const rows = Object.entries(data.department_distribution).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(([, n]) => n));
  return (
    <>
      <p style={{ margin: "0 0 0.5rem" }}>
        <strong>{data.headcount}</strong> people
      </p>
      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.3rem" }}>
        {rows.map(([dept, n]) => (
          <li key={dept} style={{ fontSize: "0.82rem" }}>
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>{dept}</span>
              <span>{n}</span>
            </div>
            <div aria-hidden style={{ height: 5, background: "#e2e8f0", borderRadius: 3 }}>
              <div style={{ width: `${(n / max) * 100}%`, height: 5, background: "#0f766e", borderRadius: 3 }} />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function monthKey(month: number, year: number) {
  return year * 12 + (month - 1);
}

function PayrollCost() {
  const q = useQuery({ queryKey: ["dash", "payroll-runs-6"], queryFn: () => listPayrollRuns(undefined, 1, 6) });
  const { money } = useMoney();
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const now = new Date();
  const thisKey = monthKey(now.getMonth() + 1, now.getFullYear());
  const find = (key: number): PayrollRun | undefined =>
    (q.data?.items ?? []).find((r) => r.run_type === "regular" && monthKey(r.month, r.year) === key) ??
    (q.data?.items ?? []).find((r) => monthKey(r.month, r.year) === key);
  const rows: Array<[string, PayrollRun | undefined]> = [
    ["This month", find(thisKey)],
    ["Last month", find(thisKey - 1)],
  ];
  return (
    <div style={{ display: "flex", gap: "1.5rem" }}>
      {rows.map(([label, run]) => (
        <div key={label}>
          <div className="stat-label">{label}</div>
          <div className="stat-value" style={{ fontSize: "1.2rem" }}>
            {run?.total_employer_cost != null ? money(run.total_employer_cost) : "No run"}
          </div>
        </div>
      ))}
    </div>
  );
}

function Cycles() {
  const q = useQuery({ queryKey: ["dash", "cycles"], queryFn: () => listPerformanceCycles(undefined, 1, 5) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  const rows = q.data?.items ?? [];
  if (!rows.length) return <p className="text-muted">No appraisal cycle yet.</p>;
  return (
    <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.85rem" }}>
      {rows.map((c) => (
        <li key={c.id}>
          {c.name} · {String(c.status).replace(/_/g, " ")}
        </li>
      ))}
    </ul>
  );
}

const iso = (d: Date) => d.toISOString().slice(0, 10);

function Attrition() {
  const to = new Date();
  const from = new Date(to.getFullYear() - 1, to.getMonth(), to.getDate());
  const q = useQuery({ queryKey: ["dash", "attrition-12m", iso(from)], queryFn: () => getAttritionReport(iso(from), iso(to)) });
  if (q.isLoading) return <p className="text-muted">Loading…</p>;
  if (!q.data) return <p className="text-muted">No data.</p>;
  return (
    <>
      <p style={{ margin: "0 0 0.4rem" }}>
        <strong>{q.data.total}</strong> left
      </p>
      <ul style={{ margin: 0, paddingLeft: "1rem", fontSize: "0.82rem" }}>
        {q.data.by_reason.map((r) => (
          <li key={r.code ?? r.label}>
            {r.label}: {r.count}
          </li>
        ))}
      </ul>
    </>
  );
}
