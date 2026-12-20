import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, DataTable, Drawer, EmptyState, PageHeader, PageShell, Select, Signed } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import { listDepartments } from "../../hr/api";
import { listLocations } from "../../identity/api";
import { fetchNetSalaryReview, type NetSalaryReviewRow } from "../api/payrunSteps";
import {
  fetchDashboardRows,
  fetchPayrollDashboard,
  type DashboardFilters,
  type DashboardRow,
  type DashboardSlice,
  type DashboardTrendPoint,
  type PayrollDashboard,
} from "../api/dashboard";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const label = (year: number, month: number) => `${MONTHS[month - 1]} ${year}`;

/**
 * Package 9 Part E (L22): the payroll dashboard. Read-only: it reports and links. Every
 * figure and chart series comes from the server (Rule 13) and follows the filter; every
 * chart opens the rows behind it. Charts are plain SVG on the design tokens (no library:
 * nothing else in the app draws charts, and SVG renders in tests).
 */
export function PayrollDashboardPage() {
  const { money } = useMoney();
  const [filters, setFilters] = useState<DashboardFilters>({});
  const [data, setData] = useState<PayrollDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [locations, setLocations] = useState<{ id: string; name: string }[]>([]);
  const [dimension, setDimension] = useState<"department" | "location">("department");
  const [review, setReview] = useState<NetSalaryReviewRow[]>([]);
  const [names, setNames] = useState<Record<string, string>>({});
  const [drill, setDrill] = useState<{ title: string; rows: DashboardRow[] } | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await fetchPayrollDashboard(filters);
      setData(d);
      setError(null);
      if (d.period) {
        const runId = d.period.run_id;
        const people = await fetchDashboardRows({ ...filters, run_id: runId });
        setNames(Object.fromEntries(people.map((p) => [p.employee_id, `${p.name} (${p.employee_code})`])));
        fetchNetSalaryReview(runId).then(setReview, () => setReview([]));
      }
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [filters]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    listDepartments({ limit: 100 }).then(
      (p) => setDepartments(p.items.map((d) => ({ id: d.id, name: d.name }))),
      () => setDepartments([]),
    );
    listLocations().then(
      (l) => setLocations(l.map((x) => ({ id: x.id, name: x.name }))),
      () => setLocations([]),
    );
  }, []);

  const openRows = async (title: string, extra: DashboardFilters) => {
    if (!data?.period) return;
    try {
      const rows = await fetchDashboardRows({ ...filters, ...extra, run_id: extra.run_id ?? data.period.run_id });
      setDrill({ title, rows });
    } catch (err) {
      setError(parseApiError(err).message);
    }
  };

  const period = data?.period ?? null;
  const slices = dimension === "department" ? data?.by_department ?? [] : data?.by_location ?? [];
  // The movement review is the package 8 endpoint; only people inside the filter are shown.
  const movement = review
    .filter((r) => names[r.employee_id] && r.reasons.length > 0 && r.reasons[0] !== "No change")
    .sort((a, b) => Math.abs(Number(b.percent_change)) - Math.abs(Number(a.percent_change)))
    .slice(0, 10);

  return (
    <PageShell>
      <PageHeader title="Payroll dashboard" description="Where payroll stands, what is waiting, and where the money goes." />

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-caption text-text-muted">
          Department
          <Select
            aria-label="Department"
            value={filters.department_id ?? ""}
            onChange={(e) => setFilters((f) => ({ ...f, department_id: e.target.value || undefined }))}
          >
            <option value="">All departments</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-caption text-text-muted">
          Location
          <Select
            aria-label="Location"
            value={filters.location_id ?? ""}
            onChange={(e) => setFilters((f) => ({ ...f, location_id: e.target.value || undefined }))}
          >
            <option value="">All locations</option>
            {locations.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </Select>
        </label>
      </div>

      {error && (
        <p role="alert" className="m-0 text-body text-danger">
          {error}
        </p>
      )}
      {!data && !error && <p className="m-0 text-caption text-text-muted">Loading the dashboard…</p>}
      {data && !period && (
        <EmptyState title="No pay run yet" description="Start a pay run and this dashboard fills in." />
      )}

      {data && period && (
        <div className="flex flex-col gap-4">
          {/* Band 1 — this period */}
          <Card title={`This period — ${label(period.year, period.month)}`} description={`${period.period_start} to ${period.period_end} · ${period.status}`}>
            <div className="grid gap-3 md:grid-cols-4">
              <Stat name="Six steps" value={`${period.steps_done} / ${period.steps_total}`} />
              <Stat name="Employees in the run" value={String(period.employees_in_run)} />
              <Stat name="Payroll processed" value={`${period.processed} / ${period.eligible}`} />
              <Stat name="Total Payroll Cost" value={money(period.cost.total)} />
            </div>
            <p data-testid="cost-equation" className="m-0 text-body text-text-primary tabular-nums">
              Gross {money(period.cost.gross)} + Employer contributions {money(period.cost.employer_contributions)} = Total{" "}
              {money(period.cost.total)}
            </p>
            <div>
              <Link to="/payroll/run" className="text-body font-medium text-accent">
                Open the pay run
              </Link>
            </div>
          </Card>

          {/* Band 2 — what is waiting */}
          <Card title="What is waiting on you">
            <ul className="m-0 grid list-none gap-3 p-0 md:grid-cols-5">
              {data.waiting.map((w) => (
                <li key={w.key}>
                  <Link
                    to={w.link}
                    data-testid={`waiting-${w.key}`}
                    className="flex h-full flex-col gap-1 rounded-card border border-border bg-surface-subtle p-3 no-underline"
                  >
                    <span className="text-section font-semibold text-text-primary tabular-nums">{w.count}</span>
                    <span className="text-caption text-text-muted">{w.label}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>

          {/* Band 3 — cost over time */}
          <Card title="Cost over time" description="Total payroll cost by period, with headcount, for the last twelve periods.">
            <TrendChart points={data.trend} money={money} onPick={(p) => void openRows(`Cost — ${label(p.year, p.month)}`, { run_id: p.run_id })} />
          </Card>

          {/* Band 4 — where the money goes */}
          <Card
            title="Where the money goes"
            actions={
              <div role="group" aria-label="Split by" className="flex gap-2">
                {(["department", "location"] as const).map((d) => (
                  <Button key={d} size="sm" variant={dimension === d ? "primary" : "secondary"} onClick={() => setDimension(d)}>
                    By {d}
                  </Button>
                ))}
              </div>
            }
          >
            <BarList
              slices={slices}
              money={money}
              onPick={(s) =>
                void openRows(s.name, dimension === "department" ? { department_id: s.id ?? undefined } : { location_id: s.id ?? undefined })
              }
            />
            {data.split && (
              <div className="grid gap-3 md:grid-cols-3">
                <Stat name="Earnings" value={money(data.split.earnings)} />
                <Stat name="Deductions" value={money(data.split.deductions)} />
                <Stat name="Contributions" value={money(data.split.contributions)} />
              </div>
            )}
          </Card>

          {/* Band 5 — movement */}
          <Card title="Movement" description="Biggest changes from last period, with the reason; joiners and leavers.">
            {movement.length > 0 && (
              <DataTable
                columns={[
                  { key: "who", header: "Employee", render: (r) => names[r.employee_id] },
                  { key: "pct", header: "Change", align: "right", render: (r) => <Signed value={r.percent_change} suffix="%" /> },
                  { key: "why", header: "Why", render: (r) => r.reasons.join("; ") },
                ]}
                rows={movement}
                rowKey={(r) => r.employee_id}
                emptyTitle="No changes"
              />
            )}
            <div className="grid gap-3 md:grid-cols-2">
              <PeopleList title={`Joiners (${data.joiners.length})`} people={data.joiners} />
              <PeopleList title={`Leavers (${data.leavers.length})`} people={data.leavers} />
            </div>
          </Card>

          {/* Band 6 — statutory liabilities */}
          <Card title="Statutory liabilities" description="What is owed for this period, to whom, and by when.">
            <DataTable
              columns={[
                { key: "c", header: "Component", render: (r) => r.component },
                { key: "a", header: "Amount", align: "right", render: (r) => money(r.amount) },
                { key: "e", header: "Employees", align: "right", render: (r) => String(r.employees) },
                {
                  key: "d",
                  header: "Due",
                  render: (r) =>
                    r.due_date ? (
                      <span className={r.overdue ? "font-semibold text-danger" : ""}>
                        {r.due_date}
                        {r.overdue ? " · overdue" : ""}
                      </span>
                    ) : (
                      <span className="text-text-muted">Due day not set</span>
                    ),
                },
              ]}
              rows={data.statutory}
              rowKey={(r) => r.component}
              emptyTitle="No statutory components configured"
            />
          </Card>
        </div>
      )}

      <Drawer open={drill !== null} onClose={() => setDrill(null)} title={drill?.title ?? ""}>
        {drill && (
          <DataTable
            columns={[
              { key: "code", header: "Employee Number", render: (r) => r.employee_code },
              { key: "name", header: "Name", render: (r) => r.name },
              { key: "dept", header: "Department", render: (r) => r.department ?? "—" },
              { key: "total", header: "Total cost", align: "right", render: (r) => money(r.total_cost) },
            ]}
            rows={drill.rows}
            rowKey={(r) => r.employee_id}
            emptyTitle="No employees"
          />
        )}
      </Drawer>
    </PageShell>
  );
}

function Stat({ name, value }: { name: string; value: string }) {
  return (
    <div className="rounded-card bg-surface-subtle p-3">
      <div className="text-caption text-text-muted">{name}</div>
      <div className="text-body font-semibold text-text-primary tabular-nums">{value}</div>
    </div>
  );
}

function PeopleList({ title, people }: { title: string; people: PayrollDashboard["joiners"] }) {
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h3 className="m-0 text-body font-semibold text-text-primary">{title}</h3>
      {people.length === 0 ? (
        <p className="m-0 text-caption text-text-muted">None this period.</p>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-1 p-0 text-body">
          {people.map((p) => (
            <li key={p.employee_id}>
              {p.name} ({p.employee_code}) · {p.on}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Cost as a line, headcount as bars behind it. Each point opens its period's rows. */
function TrendChart({
  points,
  money,
  onPick,
}: {
  points: DashboardTrendPoint[];
  money: (v: string) => string;
  onPick: (p: DashboardTrendPoint) => void;
}) {
  if (points.length === 0) return <p className="m-0 text-caption text-text-muted">No periods yet.</p>;
  const W = 600;
  const H = 180;
  const step = W / points.length;
  const maxCost = Math.max(...points.map((p) => Number(p.total_cost)), 1);
  const maxHead = Math.max(...points.map((p) => p.headcount), 1);
  const x = (i: number) => step * i + step / 2;
  const y = (v: number) => H - 20 - (v / maxCost) * (H - 40);
  const path = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(Number(p.total_cost))}`).join(" ");
  return (
    <div className="flex flex-col gap-2">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Payroll cost and headcount by period" className="w-full">
        {points.map((p, i) => {
          const h = (p.headcount / maxHead) * (H - 40);
          return <rect key={`h-${p.run_id}`} x={x(i) - step * 0.3} y={H - 20 - h} width={step * 0.6} height={h} className="fill-border" />;
        })}
        <path d={path} fill="none" className="stroke-accent" strokeWidth={2} />
        {points.map((p, i) => (
          <circle
            key={p.run_id}
            cx={x(i)}
            cy={y(Number(p.total_cost))}
            r={5}
            className="fill-accent cursor-pointer"
            role="button"
            tabIndex={0}
            aria-label={`${label(p.year, p.month)}: ${money(p.total_cost)}, ${p.headcount} people, ${money(p.cost_per_head)} per head`}
            onClick={() => onPick(p)}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onPick(p)}
          />
        ))}
        {points.map((p, i) => (
          <text key={`l-${p.run_id}`} x={x(i)} y={H - 4} textAnchor="middle" className="fill-text-muted text-caption">
            {MONTHS[p.month - 1]}
          </text>
        ))}
      </svg>
      <div className="flex flex-wrap items-center gap-4 text-caption text-text-muted" aria-label="Legend">
        <span className="flex items-center gap-1">
          <svg viewBox="0 0 16 4" className="h-1 w-4" aria-hidden="true"><rect width={16} height={4} className="fill-accent" /></svg>
          Total cost (left scale, up to {money(String(maxCost))})
        </span>
        <span className="flex items-center gap-1">
          <svg viewBox="0 0 8 8" className="h-2 w-2" aria-hidden="true"><rect width={8} height={8} className="fill-border" /></svg>
          Headcount (up to {maxHead})
        </span>
        <span>Select a point to see its people.</span>
      </div>
    </div>
  );
}

/** One bar per slice; each opens the rows behind it. */
function BarList({
  slices,
  money,
  onPick,
}: {
  slices: DashboardSlice[];
  money: (v: string) => string;
  onPick: (s: DashboardSlice) => void;
}) {
  if (slices.length === 0) return <p className="m-0 text-caption text-text-muted">No cost in this period.</p>;
  const max = Math.max(...slices.map((s) => Number(s.total_cost)), 1);
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0">
      {slices.map((s) => (
        <li key={`${s.id}-${s.name}`}>
          <button
            type="button"
            onClick={() => onPick(s)}
            aria-label={`${s.name}: ${money(s.total_cost)}, ${s.headcount} people`}
            className="flex w-full cursor-pointer flex-col gap-1 rounded-control border-0 bg-transparent p-0 text-left"
          >
            <span className="flex justify-between text-caption text-text-secondary">
              <span>{s.name}</span>
              <span className="tabular-nums">
                {money(s.total_cost)} · {s.headcount}
              </span>
            </span>
            <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="h-2 w-full" aria-hidden="true">
              <rect x={0} y={0} width={100} height={6} className="fill-surface-subtle" />
              <rect x={0} y={0} width={(Number(s.total_cost) / max) * 100} height={6} className="fill-accent" />
            </svg>
          </button>
        </li>
      ))}
    </ul>
  );
}

export default PayrollDashboardPage;
