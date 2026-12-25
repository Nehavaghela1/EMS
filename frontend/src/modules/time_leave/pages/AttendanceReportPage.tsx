import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button, Drawer, EmptyState, PageHeader, Select } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { gridCells } from "../../../shared/components/gridLayout";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, formatDateTime } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { listDepartments, listEmployees } from "../../hr/api";
import { listLocations } from "../../identity/api";
import {
  exportAttendanceReport,
  getAttendanceReport,
  getAttendanceReportDay,
  listShifts,
  type ReportFilter,
  type ReportRow,
  type ReportState,
} from "../api";

/**
 * Package 22 (O42-O48): the HR attendance report. Every employee down, the month across,
 * one cell per day. Every state, code, total and LOP figure comes from the server (the
 * pay run's own resolver); this page only colours and lays them out. The month and the
 * filters live in the address; a saved view keeps the columns, conditions and layout.
 */

const STATE_STYLE: Record<ReportState, string> = {
  present: "bg-emerald-100 text-emerald-900",
  half_day: "bg-lime-100 text-lime-900",
  absent: "bg-red-100 text-red-900",
  leave: "bg-sky-100 text-sky-900",
  holiday: "bg-violet-100 text-violet-900",
  week_off: "bg-slate-100 text-slate-500",
  missed_punch: "bg-amber-100 text-amber-900",
  awaiting_correction: "bg-orange-100 text-orange-900",
  not_employed: "bg-white text-slate-300",
};

const PAGE_SIZE = 50;
const EMPLOYMENT_TYPES = ["full_time", "part_time", "contract", "intern", "freelancer"] as const;

interface ColumnDef {
  key: string;
  header: string;
  render: (row: ReportRow) => string;
}

const LEAD_COLUMNS: ColumnDef[] = [
  { key: "employee_name", header: "Employee", render: (r) => r.employee_name },
  { key: "employee_code", header: "Code", render: (r) => r.employee_code ?? "" },
];
const TOTAL_COLUMNS: ColumnDef[] = [
  { key: "present", header: "Present", render: (r) => r.totals.present },
  { key: "absent", header: "Absent", render: (r) => r.totals.absent },
  { key: "leave", header: "Leave", render: (r) => r.totals.leave },
  { key: "lop", header: "LOP days", render: (r) => r.totals.lop },
  { key: "hours", header: "Hours", render: (r) => r.totals.hours },
  { key: "overtime_hours", header: "Overtime hours", render: (r) => r.totals.overtime_hours },
];
const ALL_COLUMNS = [...LEAD_COLUMNS, ...TOTAL_COLUMNS];

function lastMonth(): string {
  const now = new Date();
  const d = new Date(Date.UTC(now.getFullYear(), now.getMonth() - 1, 1));
  return d.toISOString().slice(0, 7);
}

export function AttendanceReportPage() {
  const [params, setParams] = useSearchParams();
  const period = /^\d{4}-\d{2}$/.test(params.get("month") ?? "") ? (params.get("month") as string) : lastMonth();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const filter: ReportFilter = {
    year: Number(period.slice(0, 4)),
    month: Number(period.slice(5, 7)),
    department_id: params.get("department_id") ?? undefined,
    location_id: params.get("location_id") ?? undefined,
    shift_id: params.get("shift_id") ?? undefined,
    employment_type: params.get("employment_type") ?? undefined,
    manager_id: params.get("manager_id") ?? undefined,
  };
  const [open, setOpen] = useState<{ employeeId: string; name: string; date: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canExport = useCan("time_leave.attendance_export", "operate", "company");
  const canFilterOrg = useCan("time_leave.attendance", "view", "company");

  const report = useQuery({
    queryKey: ["attendance-report", filter, page],
    queryFn: () => getAttendanceReport(filter, page, PAGE_SIZE),
  });
  const departments = useQuery({
    queryKey: ["departments", "attendance-report"],
    queryFn: () => listDepartments({ limit: 100 }),
    enabled: canFilterOrg,
  });
  const locations = useQuery({ queryKey: ["locations", "attendance-report"], queryFn: listLocations, enabled: canFilterOrg });
  const shifts = useQuery({ queryKey: ["shifts", "attendance-report"], queryFn: () => listShifts(1, 100) });
  const managers = useQuery({
    queryKey: ["employees", "attendance-report-managers"],
    queryFn: () => listEmployees({ page: 1, limit: 100 }),
    enabled: canFilterOrg,
  });

  const list = useListView({
    entity: "attendance_report",
    columns: ALL_COLUMNS,
    rows: report.data?.rows,
    rowKey: (r: ReportRow) => r.employee_id,
  });
  const shown = new Set(list.columns.map((c) => c.key));
  const lead = LEAD_COLUMNS.filter((c) => shown.has(c.key));
  const totals = TOTAL_COLUMNS.filter((c) => shown.has(c.key));
  const layout = useMemo(() => ({ ...list.layout, frozen: Math.max(1, list.layout.frozen) }), [list.layout]);
  const grid = gridCells(
    [...lead.map((c) => c.key), ...(report.data?.column_totals ?? []).map((c) => c.date)],
    layout,
  );

  function set(next: Record<string, string | null>) {
    const merged = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v) merged.set(k, v);
      else merged.delete(k);
    }
    if (!("page" in next)) merged.delete("page");
    setParams(merged, { replace: true });
  }

  const data = report.data;
  const legend = data?.legend ?? [];
  const labelOf = Object.fromEntries(legend.map((l) => [l.state, l.label])) as Record<ReportState, string>;

  return (
    <div className="space-y-4">
      <PageHeader
        description="Every employee down, the month across. Each cell is the day the pay run sees; hover for hours, click for the day."
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            {canExport && (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void exportAttendanceReport(filter, "grid").catch((e) => setError(parseApiError(e).message))}
                >
                  Export
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void exportAttendanceReport(filter, "breakdown").catch((e) => setError(parseApiError(e).message))}
                >
                  Export per person
                </Button>
              </>
            )}
            <Button variant="secondary" size="sm" onClick={() => window.print()}>
              Print
            </Button>
          </div>
        }
      />
      <div className="flex flex-wrap items-end gap-3 print:hidden" role="group" aria-label="Report filters">
        <label className="text-sm">
          <span className="block text-text-secondary">Month</span>
          <input
            type="month"
            aria-label="Month"
            className="rounded-md border border-border px-2 py-1.5"
            value={period}
            onChange={(e) => e.target.value && set({ month: e.target.value })}
          />
        </label>
        {canFilterOrg && (
          <>
            <FilterSelect label="Department" value={filter.department_id} onChange={(v) => set({ department_id: v })}>
              {(departments.data?.items ?? []).map((d) => ({ value: d.id, label: d.name }))}
            </FilterSelect>
            <FilterSelect label="Location" value={filter.location_id} onChange={(v) => set({ location_id: v })}>
              {(locations.data ?? []).map((l) => ({ value: l.id, label: l.name }))}
            </FilterSelect>
            <FilterSelect label="Manager" value={filter.manager_id} onChange={(v) => set({ manager_id: v })}>
              {(managers.data?.items ?? []).map((e) => ({ value: e.id, label: `${e.first_name} ${e.last_name ?? ""}`.trim() }))}
            </FilterSelect>
          </>
        )}
        <FilterSelect label="Shift" value={filter.shift_id} onChange={(v) => set({ shift_id: v })}>
          {(shifts.data?.items ?? []).map((s) => ({ value: s.id, label: s.name }))}
        </FilterSelect>
        <FilterSelect label="Employment type" value={filter.employment_type} onChange={(v) => set({ employment_type: v })}>
          {EMPLOYMENT_TYPES.map((t) => ({ value: t, label: t.replace("_", " ") }))}
        </FilterSelect>
      </div>
      {error && (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      )}
      {report.isLoading ? (
        <p className="text-text-secondary">Working out the month…</p>
      ) : report.isError || !data ? (
        <p role="alert" className="text-sm text-red-700">
          {parseApiError(report.error).message}
        </p>
      ) : data.total === 0 ? (
        <EmptyState title="Nobody to show" description="No one in this filter was employed in this month." />
      ) : (
        <section aria-label="Attendance report" className="space-y-2">
          <ListHeader list={list} noExport />
          <ul className="flex flex-wrap gap-2 text-xs" aria-label="Legend">
            {legend.map((l) => (
              <li key={l.state} className={`rounded px-1.5 py-0.5 ${STATE_STYLE[l.state]}`}>
                <strong>{l.code}</strong> {l.label}
              </li>
            ))}
          </ul>
          {data.finalized_run && (
            <p className="text-xs text-text-secondary">
              This month's pay run is approved. A row marked ⚠ has changed since: the run paid a different LOP.
            </p>
          )}
          <div className="overflow-x-auto">
            <table className={`text-xs ${grid.tableClass}`}>
              <thead>
                <tr>
                  {lead.map((c) => {
                    const cell = grid.cell(c.key);
                    return (
                      <th key={c.key} className={`bg-surface px-2 py-1 text-left ${cell.className}`} style={cell.style}>
                        {c.header}
                      </th>
                    );
                  })}
                  {data.column_totals.map((c) => (
                    <th key={c.date} className="px-1 py-1 text-center font-medium" title={formatDate(c.date)}>
                      {Number(c.date.slice(8, 10))}
                    </th>
                  ))}
                  {totals.map((c) => (
                    <th key={c.key} className="px-2 py-1 text-right">
                      {c.header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.rows.map((row) => (
                  <tr key={row.employee_id} className="border-t border-border">
                    {lead.map((c, i) => {
                      const cell = grid.cell(c.key);
                      return (
                        <th
                          key={c.key}
                          scope={i === 0 ? "row" : undefined}
                          className={`bg-surface px-2 py-1 text-left font-normal whitespace-nowrap ${cell.className}`}
                          style={cell.style}
                        >
                          {c.render(row)}
                          {i === 0 && row.lop_differs && (
                            <span
                              className="ml-1 rounded bg-amber-100 px-1 text-amber-900"
                              title={`The approved run paid ${row.run_lop_days} LOP days; attendance now gives ${row.totals.lop}.`}
                            >
                              ⚠
                            </span>
                          )}
                        </th>
                      );
                    })}
                    {row.cells.map((cell) => (
                      <td key={cell.date} className="p-0.5">
                        <button
                          type="button"
                          className={`block w-8 rounded text-center ${STATE_STYLE[cell.state]} ${cell.deferred ? "opacity-60" : ""}`}
                          title={`${formatDate(cell.date)} · ${labelOf[cell.state] ?? cell.state}${cell.hours ? ` · ${cell.hours} h` : ""}${
                            Number(cell.lop) > 0 ? ` · LOP ${cell.lop}` : ""
                          }${cell.deferred ? " · after the cut-off" : ""}`}
                          aria-label={`${row.employee_name}, ${cell.date}: ${labelOf[cell.state] ?? cell.state}`}
                          onClick={() => setOpen({ employeeId: row.employee_id, name: row.employee_name, date: cell.date })}
                        >
                          {cell.code}
                        </button>
                      </td>
                    ))}
                    {totals.map((c) => (
                      <td key={c.key} className="px-2 py-1 text-right tabular-nums" data-testid={`total-${c.key}`}>
                        {c.render(row)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-border font-medium">
                  {lead.map((c, i) => {
                    const cell = grid.cell(c.key);
                    return (
                      <th key={c.key} className={`bg-surface px-2 py-1 text-left ${cell.className}`} style={cell.style}>
                        {i === 0 ? "Present each day" : ""}
                      </th>
                    );
                  })}
                  {data.column_totals.map((c) => (
                    <td key={c.date} className="px-1 py-1 text-center tabular-nums" data-testid="column-present">
                      {c.present}
                    </td>
                  ))}
                  {totals.map((c) => (
                    <td key={c.key} />
                  ))}
                </tr>
              </tfoot>
            </table>
          </div>
          <nav className="flex items-center gap-3 text-sm print:hidden" aria-label="Pages">
            <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>
              Previous
            </Button>
            <span>
              Page {data.page} of {data.pages} · {data.total} people
            </span>
            <Button variant="ghost" size="sm" disabled={page >= data.pages} onClick={() => set({ page: String(page + 1) })}>
              Next
            </Button>
          </nav>
        </section>
      )}
      {open && <DayDrawer {...open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function FilterSelect({
  label,
  value,
  onChange,
  children,
}: {
  label: string;
  value: string | undefined;
  onChange: (value: string | null) => void;
  children: { value: string; label: string }[];
}) {
  return (
    <label className="text-sm">
      <span className="block text-text-secondary">{label}</span>
      <Select aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">All</option>
        {children.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    </label>
  );
}

function DayDrawer({ employeeId, name, date, onClose }: { employeeId: string; name: string; date: string; onClose: () => void }) {
  const day = useQuery({
    queryKey: ["attendance-report-day", employeeId, date],
    queryFn: () => getAttendanceReportDay(employeeId, date),
  });
  const d = day.data;
  return (
    <Drawer open onClose={onClose} title={`${name} · ${formatDate(date)}`}>
      {day.isLoading ? (
        <p className="text-text-secondary">Loading the day…</p>
      ) : day.isError || !d ? (
        <p role="alert" className="text-sm text-red-700">
          {parseApiError(day.error).message}
        </p>
      ) : (
        <div className="space-y-4 text-sm">
          <p>
            <span className={`rounded px-1.5 py-0.5 ${STATE_STYLE[d.state]}`}>{d.code}</span>{" "}
            {d.hours ? `${d.hours} hours` : "No hours recorded"} · LOP {d.lop}
            {Number(d.paid_leave) > 0 && ` · paid leave ${d.paid_leave}`}
            {d.deferred && " · after the attendance cut-off (settled next month)"}
          </p>
          <section aria-label="Punches">
            <h3 className="font-semibold">Punches</h3>
            {d.punches.length === 0 ? (
              <p className="text-text-secondary">No punches.</p>
            ) : (
              <ul>
                {d.punches.map((p) => (
                  <li key={`${p.at}-${p.direction}`}>
                    {formatDateTime(p.at)} · {p.direction === "in" ? "In" : "Out"} · {p.source}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <section aria-label="Corrections">
            <h3 className="font-semibold">Corrections</h3>
            {d.corrections.length === 0 ? (
              <p className="text-text-secondary">None asked.</p>
            ) : (
              <ul>
                {d.corrections.map((c) => (
                  <li key={c.requested_at}>
                    {c.reason} · {c.status}
                    {c.decided_by && ` by ${c.decided_by}`}
                  </li>
                ))}
              </ul>
            )}
          </section>
          {d.leaves.length > 0 && (
            <section aria-label="Leave">
              <h3 className="font-semibold">Leave</h3>
              <ul>
                {d.leaves.map((l) => (
                  <li key={`${l.leave_type}-${l.start_date}`}>
                    {l.leave_type} · {l.status}
                    {l.is_half_day && " · half day"}
                    {l.decided_by && ` by ${l.decided_by}`}
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section aria-label="Approval trail">
            <h3 className="font-semibold">Approval trail</h3>
            {d.trail.length === 0 ? (
              <p className="text-text-secondary">Nothing asked or decided for this day.</p>
            ) : (
              <ol className="space-y-1">
                {d.trail.map((t, i) => (
                  <li key={`${t.at}-${i}`}>
                    {formatDateTime(t.at)} · {t.event}
                    {t.by && ` · ${t.by}`}
                    {t.note && ` · “${t.note}”`}
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      )}
    </Drawer>
  );
}
