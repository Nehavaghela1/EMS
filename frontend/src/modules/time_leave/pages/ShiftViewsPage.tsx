import { useMemo, useState, type CSSProperties, type DragEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, DataTable, EmptyState, PageHeader, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { gridCells, type GridSelection } from "../../../shared/components/gridLayout";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate, todayIso } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { listDepartments } from "../../hr/api";
import { listLocations } from "../../identity/api";
import {
  createRosterChange,
  decideRosterChange,
  deleteShiftOverride,
  setShiftOverride,
  discardRosterChange,
  exportRoster,
  getRoster,
  publishRoster,
  type Roster,
  type RosterDay,
  type RosterFilter,
  type RosterRow,
  type RosterWarning,
  type ShiftViewMode,
} from "../api";
import {
  addDaysIso,
  calendarWeeks,
  cellLabel,
  peopleByShift,
  rangeDates,
  timelineBars,
} from "../components/shiftViewModel";

/**
 * Package 22 (O35-O41): four ways to look at the same roster, switched from one control.
 * The mode, the filter and the date range live in the address, and the selection in this
 * page, so switching mode never loses any of them (O36). Every cell, warning and
 * permission comes from the server.
 */

export const SHIFT_VIEW_MODES: { id: ShiftViewMode; label: string }[] = [
  { id: "list", label: "List" },
  { id: "timeline", label: "Timeline" },
  { id: "calendar", label: "Calendar" },
  { id: "roster", label: "Roster" },
];
const LENGTHS = [7, 14, 28, 31] as const;
const HOUR_PX = 6;
const OFF = "__off__";
const DRAG_SHIFT = "application/x-shift";
const DRAG_CELL = "application/x-roster-cell";

function mondayOfToday(): string {
  const now = new Date();
  const d = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}

function dayHeading(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
    weekday: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

function clock(t: string | null): string {
  return t ? t.slice(0, 5) : "";
}

export function ShiftViewsPage() {
  const [params, setParams] = useSearchParams();
  const queryClient = useQueryClient();
  const mode = (SHIFT_VIEW_MODES.find((m) => m.id === params.get("view"))?.id ?? "list") as ShiftViewMode;
  const from = params.get("from") ?? mondayOfToday();
  const length = Number(params.get("days")) || 7;
  const filter: RosterFilter = {
    from,
    to: addDaysIso(from, length - 1),
    department_id: params.get("department_id") ?? undefined,
    location_id: params.get("location_id") ?? undefined,
    shift_id: params.get("shift_id") ?? undefined,
  };
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [onlySelected, setOnlySelected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const canChange = useCan("time_leave.shift_assignments", "operate", "team");
  const canFilterOrg = useCan("time_leave.shifts", "configure", "company");

  const roster = useQuery({ queryKey: ["shift-roster", filter], queryFn: () => getRoster(filter) });
  const departments = useQuery({
    queryKey: ["departments", "shift-views"],
    queryFn: () => listDepartments({ limit: 100 }),
    enabled: canFilterOrg,
  });
  const locations = useQuery({ queryKey: ["locations", "shift-views"], queryFn: listLocations, enabled: canFilterOrg });

  function set(next: Record<string, string | null>) {
    const merged = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v) merged.set(k, v);
      else merged.delete(k);
    }
    setParams(merged, { replace: true });
  }

  async function act(work: () => Promise<unknown>, done: string) {
    setError(null);
    setNotice(null);
    try {
      await work();
      setNotice(done);
      await queryClient.invalidateQueries({ queryKey: ["shift-roster"] });
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  const data = roster.data;
  const rows = useMemo(
    () => (data?.rows ?? []).filter((r) => !onlySelected || selected.has(r.employee_id)),
    [data, onlySelected, selected],
  );
  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="space-y-4">
      <PageHeader
        description="Who works which shift: the same roster as a list, an hourly timeline, a month calendar or the roster grid."
        actions={
          <div className="flex flex-wrap gap-2 print:hidden">
            <Button variant="secondary" size="sm" onClick={() => void exportRoster(mode, filter).catch((e) => setError(parseApiError(e).message))}>
              Export
            </Button>
            <Button variant="secondary" size="sm" onClick={() => window.print()}>
              Print
            </Button>
          </div>
        }
      />
      <div className="flex flex-wrap items-end gap-3 print:hidden" role="group" aria-label="Shift view">
        <div className="flex rounded-md border border-border" role="tablist" aria-label="View">
          {SHIFT_VIEW_MODES.map((m) => (
            <button
              key={m.id}
              type="button"
              role="tab"
              aria-selected={mode === m.id}
              className={`px-3 py-1.5 text-sm ${mode === m.id ? "bg-primary text-white" : "text-text-secondary"}`}
              onClick={() => set({ view: m.id })}
            >
              {m.label}
            </button>
          ))}
        </div>
        <label className="text-sm">
          <span className="block text-text-secondary">From</span>
          <input
            type="date"
            aria-label="From"
            className="rounded-md border border-border px-2 py-1.5"
            value={from}
            onChange={(e) => e.target.value && set({ from: e.target.value })}
          />
        </label>
        <label className="text-sm">
          <span className="block text-text-secondary">Days</span>
          <Select aria-label="Days" value={length} onChange={(e) => set({ days: e.target.value })}>
            {LENGTHS.map((n) => (
              <option key={n} value={n}>
                {n === 7 ? "1 week" : n === 14 ? "2 weeks" : `${n} days`}
              </option>
            ))}
          </Select>
        </label>
        {canFilterOrg && (
          <>
            <label className="text-sm">
              <span className="block text-text-secondary">Department</span>
              <Select aria-label="Department" value={filter.department_id ?? ""} onChange={(e) => set({ department_id: e.target.value })}>
                <option value="">All</option>
                {(departments.data?.items ?? []).map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </Select>
            </label>
            <label className="text-sm">
              <span className="block text-text-secondary">Location</span>
              <Select aria-label="Location" value={filter.location_id ?? ""} onChange={(e) => set({ location_id: e.target.value })}>
                <option value="">All</option>
                {(locations.data ?? []).map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </Select>
            </label>
          </>
        )}
        <label className="text-sm">
          <span className="block text-text-secondary">Shift</span>
          <Select aria-label="Shift" value={filter.shift_id ?? ""} onChange={(e) => set({ shift_id: e.target.value })}>
            <option value="">All</option>
            {(data?.shifts ?? []).map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
        </label>
        <div className="flex items-center gap-2 text-sm" aria-live="polite">
          <span>{selected.size} selected</span>
          {selected.size > 0 && (
            <>
              <label className="flex items-center gap-1">
                <input type="checkbox" checked={onlySelected} onChange={(e) => setOnlySelected(e.target.checked)} />
                Only selected
              </label>
              <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>
                Clear
              </Button>
            </>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {notice}
        </p>
      )}
      {roster.isLoading ? (
        <p className="text-text-secondary">Loading the roster…</p>
      ) : roster.isError || !data ? (
        <p role="alert" className="text-sm text-red-700">
          {parseApiError(roster.error).message}
        </p>
      ) : data.rows.length === 0 ? (
        <EmptyState title="Nobody to show" description="No one in this filter has a shift in these days." />
      ) : (
        <>
          {(mode === "timeline" || mode === "roster") && <WarningsPanel warnings={data.warnings} />}
          {mode === "list" && <ListMode rows={rows} selected={selected} onToggle={toggle} onSelectAll={setSelected} />}
          {mode === "timeline" && <TimelineMode data={data} rows={rows} from={filter.from} days={length} selected={selected} onToggle={toggle} />}
          {mode === "calendar" && <CalendarMode rows={rows} from={filter.from} to={filter.to} />}
          {mode === "roster" && (
            <RosterMode
              data={data}
              rows={rows}
              from={filter.from}
              to={filter.to}
              canChange={canChange}
              canCorrect={canFilterOrg}
              selected={selected}
              onToggle={toggle}
              act={act}
            />
          )}
        </>
      )}
    </div>
  );
}

function WarningsPanel({ warnings }: { warnings: RosterWarning[] }) {
  if (warnings.length === 0) {
    return <p className="text-sm text-emerald-700">No coverage gaps, rest or run-length warnings in these days.</p>;
  }
  return (
    <details className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm" open>
      <summary className="cursor-pointer font-medium text-amber-900">
        {warnings.length} {warnings.length === 1 ? "warning" : "warnings"}
      </summary>
      <ul className="mt-2 space-y-1" aria-label="Roster warnings">
        {warnings.map((w, i) => (
          <li key={`${w.kind}-${w.date}-${w.employee_id ?? ""}-${i}`}>
            <strong>{formatDate(w.date)}</strong> {w.employee_name ? `· ${w.employee_name} · ` : "· "}
            {w.detail}
          </li>
        ))}
      </ul>
    </details>
  );
}

// ── List ──────────────────────────────────────────────────────────────────────────

interface ListRow {
  key: string;
  employee_id: string;
  employee_name: string;
  employee_code: string;
  date: string;
  shift: string;
  start: string;
  end: string;
  next_day: string;
  change: string;
}

const LIST_COLUMNS: DataTableColumn<ListRow>[] = [
  { key: "employee_name", header: "Employee", render: (r) => r.employee_name },
  { key: "employee_code", header: "Code", render: (r) => r.employee_code },
  { key: "date", header: "Date", render: (r) => formatDate(r.date) },
  { key: "shift", header: "Shift", render: (r) => r.shift },
  { key: "start", header: "Starts", render: (r) => r.start },
  { key: "end", header: "Ends", render: (r) => (r.next_day ? `${r.end} (next day)` : r.end) },
  { key: "change", header: "Change", render: (r) => r.change },
];

function ListMode({
  rows,
  selected,
  onToggle,
  onSelectAll,
}: {
  rows: RosterRow[];
  selected: Set<string>;
  onToggle: (id: string) => void;
  onSelectAll: (ids: Set<string>) => void;
}) {
  const flat = useMemo<ListRow[]>(
    () =>
      rows.flatMap((r) =>
        r.days
          .filter((d) => d.shift_id || d.day_off || d.change)
          .map((d) => ({
            key: `${r.employee_id}:${d.date}`,
            employee_id: r.employee_id,
            employee_name: r.employee_name,
            employee_code: r.employee_code ?? "",
            date: d.date,
            shift: cellLabel(d),
            start: clock(d.start_time),
            end: clock(d.end_time),
            next_day: d.crosses_midnight ? "yes" : "",
            change: d.change ? `${d.change.status === "draft" ? "Draft" : "Pending"}: ${d.change.shift_name ?? "Day off"}` : "",
          })),
      ),
    [rows],
  );
  const list = useListView({ entity: "shift_schedule", columns: LIST_COLUMNS, rows: flat, rowKey: (r: ListRow) => r.key });
  const people = [...new Set(flat.map((r) => r.employee_id))];
  const selection: GridSelection<ListRow> = {
    isSelected: (r) => selected.has(r.employee_id),
    toggle: (r) => onToggle(r.employee_id),
    allSelected: people.length > 0 && people.every((p) => selected.has(p)),
    someSelected: people.some((p) => selected.has(p)),
    toggleAll: () => onSelectAll(people.every((p) => selected.has(p)) ? new Set() : new Set(people)),
  };
  return (
    <section aria-label="List view">
      <ListHeader list={list} noExport />
      <DataTable
        columns={list.columns}
        rows={list.rows}
        rowKey={(r) => r.key}
        layout={list.layout}
        onResize={list.setWidth}
        selection={selection}
        selectLabel={(r) => `Select ${r.employee_name}`}
        emptyTitle="No shifts in this view"
      />
    </section>
  );
}

// ── Timeline ──────────────────────────────────────────────────────────────────────

function PersonCell({
  row,
  selected,
  onToggle,
  warnings,
  className,
  style,
}: {
  row: RosterRow;
  selected: boolean;
  onToggle: (id: string) => void;
  warnings: RosterWarning[];
  className: string;
  style: CSSProperties | undefined;
}) {
  return (
    <th scope="row" className={`bg-surface px-2 py-1 text-left font-normal whitespace-nowrap ${className}`} style={style}>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={selected} onChange={() => onToggle(row.employee_id)} aria-label={`Select ${row.employee_name}`} />
        <span>
          {row.employee_name}
          {row.employee_code && <span className="text-text-secondary"> · {row.employee_code}</span>}
        </span>
        {warnings.length > 0 && (
          <span className="rounded bg-amber-100 px-1 text-xs text-amber-900" title={warnings.map((w) => w.detail).join("\n")}>
            ⚠ {warnings.length}
          </span>
        )}
      </label>
    </th>
  );
}

function TimelineMode({
  data,
  rows,
  from,
  days,
  selected,
  onToggle,
}: {
  data: Roster;
  rows: RosterRow[];
  from: string;
  days: number;
  selected: Set<string>;
  onToggle: (id: string) => void;
}) {
  const dates = rangeDates(from, addDaysIso(from, days - 1));
  const width = days * 24 * HOUR_PX;
  const grid = gridCells(["employee", "hours"], { widths: {}, frozen: 1, density: "compact" });
  const name = grid.cell("employee");
  const gaps = data.warnings.filter((w) => w.kind === "no_cover");
  return (
    <section aria-label="Timeline view" className="overflow-x-auto">
      <p className="mb-1 text-xs text-text-secondary">
        One bar per shift; a night shift runs over midnight as one bar.
        {data.night_window_start && ` Night: ${data.night_window_start}–${data.night_window_end}.`}
      </p>
      <table className={`text-xs ${grid.tableClass}`}>
        <thead>
          <tr>
            <th className={`bg-surface px-2 py-1 text-left ${name.className}`} style={name.style}>
              Employee
            </th>
            <th className="p-0">
              <div className="relative flex" style={{ width }}>
                {dates.map((d) => (
                  <div key={d} className="border-l border-border px-1 text-left font-medium" style={{ width: 24 * HOUR_PX }}>
                    {dayHeading(d)}
                  </div>
                ))}
              </div>
            </th>
          </tr>
          <tr>
            <th className={`bg-surface px-2 py-1 text-left font-normal ${name.className}`} style={name.style}>
              Coverage
            </th>
            <td className="p-0">
              <div className="relative h-3" style={{ width }} aria-label="Hours nobody is rostered">
                {gaps.map((g) => (
                  <span
                    key={`${g.date}-${g.from_hour}`}
                    className="absolute top-0 h-3 bg-red-300"
                    title={`${formatDate(g.date)}: ${g.detail}`}
                    data-testid="coverage-gap"
                    style={{
                      left: (rangeDates(from, g.date).length - 1) * 24 * HOUR_PX + (g.from_hour ?? 0) * HOUR_PX,
                      width: ((g.to_hour ?? 0) - (g.from_hour ?? 0)) * HOUR_PX,
                    }}
                  />
                ))}
              </div>
            </td>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.employee_id} className="border-t border-border">
              <PersonCell
                row={row}
                selected={selected.has(row.employee_id)}
                onToggle={onToggle}
                warnings={data.warnings.filter((w) => w.employee_id === row.employee_id)}
                className={name.className}
                style={name.style}
              />
              <td className="p-0">
                <div className="relative h-6" style={{ width }}>
                  {timelineBars(row, from, days).map((bar) => (
                    <span
                      key={bar.key}
                      data-testid="shift-bar"
                      className={`absolute top-1 h-4 truncate rounded px-1 text-white ${
                        bar.status ? "bg-amber-500" : "bg-indigo-500"
                      } ${selected.has(row.employee_id) ? "ring-2 ring-primary" : ""}`}
                      title={`${bar.label} ${bar.crossesMidnight ? "(ends the next day)" : ""}${bar.status ? ` · ${bar.status}` : ""}`}
                      style={{ left: bar.offsetHours * HOUR_PX, width: bar.lengthHours * HOUR_PX }}
                    >
                      {bar.label}
                    </span>
                  ))}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// ── Calendar ──────────────────────────────────────────────────────────────────────

function CalendarMode({ rows, from, to }: { rows: RosterRow[]; from: string; to: string }) {
  const weeks = calendarWeeks(from, to);
  return (
    <section aria-label="Calendar view" className="overflow-x-auto">
      <table className="w-full table-fixed text-xs">
        <thead>
          <tr>
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => (
              <th key={d} className="px-1 py-1 text-left text-text-secondary">
                {d}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeks.map((week, i) => (
            <tr key={i} className="align-top">
              {week.map((date, j) => (
                <td key={date ?? `blank-${i}-${j}`} className="h-24 border border-border p-1">
                  {date && (
                    <>
                      <div className="font-medium">{formatDate(date)}</div>
                      <ul>
                        {peopleByShift(rows, date).map(({ shift, people }) => (
                          <li key={shift} title={people.join(", ")}>
                            <span className="font-medium">{shift}</span> · {people.length}
                          </li>
                        ))}
                      </ul>
                    </>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

// ── Roster grid ───────────────────────────────────────────────────────────────────

function RosterMode({
  data,
  rows,
  from,
  to,
  canChange,
  canCorrect,
  selected,
  onToggle,
  act,
}: {
  data: Roster;
  rows: RosterRow[];
  from: string;
  to: string;
  canChange: boolean;
  /** HR (time_leave.shifts configure): correct a day that has passed, or clear a correction. */
  canCorrect: boolean;
  selected: Set<string>;
  onToggle: (id: string) => void;
  act: (work: () => Promise<unknown>, done: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState<string | null>(null);
  const dates = rangeDates(from, to);
  const grid = gridCells(["employee", ...dates], { widths: {}, frozen: 1, density: "compact" });
  const name = grid.cell("employee");
  const batch = data.change_mode === "batch";
  const verb = batch ? "Draft saved: publish to make it live." : "Roster changed.";

  // Package 25 phase 3: a day that has passed is corrected (what the person really worked),
  // not planned; coming days keep the roster's drafts and publish.
  const today = todayIso();
  function assign(employeeId: string, date: string, shiftId: string | null) {
    if (date < today) {
      void act(() => setShiftOverride({ employee_id: employeeId, date, shift_id: shiftId }), "Day corrected.");
      return;
    }
    void act(() => createRosterChange({ kind: "assign", employee_id: employeeId, date, shift_id: shiftId }), verb);
  }

  function drop(e: DragEvent, row: RosterRow, date: string) {
    e.preventDefault();
    const shift = e.dataTransfer.getData(DRAG_SHIFT);
    if (shift) {
      assign(row.employee_id, date, shift === OFF ? null : shift);
      return;
    }
    const cell = e.dataTransfer.getData(DRAG_CELL);
    if (!cell) return;
    const [otherId, otherDate] = cell.split("|");
    if (otherId === row.employee_id) return;
    if (otherDate !== date) {
      void act(() => Promise.reject(new Error("Drop a swap on the same day.")), "");
      return;
    }
    void act(
      () => createRosterChange({ kind: "swap", employee_id: otherId, date, other_employee_id: row.employee_id }),
      batch ? "Swap drafted: publish to send it on." : "Swap sent for approval.",
    );
  }

  return (
    <section aria-label="Roster view" className="space-y-2">
      {canChange && (
        <div className="flex flex-wrap items-center gap-2 text-xs print:hidden" aria-label="Shifts to drag">
          <span className="text-text-secondary">Drag onto a day:</span>
          {[...data.shifts.map((s) => ({ id: s.id, label: `${s.name} ${clock(s.start_time)}–${clock(s.end_time)}` })), { id: OFF, label: "Day off" }].map((s) => (
            <span
              key={s.id}
              draggable
              onDragStart={(e) => e.dataTransfer.setData(DRAG_SHIFT, s.id)}
              className="cursor-grab rounded border border-border bg-surface px-2 py-0.5"
            >
              {s.label}
            </span>
          ))}
          <span className="text-text-secondary">· drag one person's day onto another's to swap</span>
          {data.can_publish && (
            <Button size="sm" onClick={() => void act(async () => {
              const r = await publishRoster(from, to);
              return r;
            }, "Roster published.")}>
              Publish {data.draft_count} {data.draft_count === 1 ? "change" : "changes"}
            </Button>
          )}
        </div>
      )}
      <div className="overflow-x-auto">
        <table className={`text-xs ${grid.tableClass}`}>
          <thead>
            <tr>
              <th className={`bg-surface px-2 py-1 text-left ${name.className}`} style={name.style}>
                Employee
              </th>
              {dates.map((d) => (
                <th key={d} className="px-1 py-1 font-medium whitespace-nowrap">
                  {dayHeading(d)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.employee_id} className="border-t border-border">
                <PersonCell
                  row={row}
                  selected={selected.has(row.employee_id)}
                  onToggle={onToggle}
                  warnings={data.warnings.filter((w) => w.employee_id === row.employee_id)}
                  className={name.className}
                  style={name.style}
                />
                {row.days.map((day) => (
                  <td
                    key={day.date}
                    className="px-1 py-1 align-top"
                    onDragOver={canChange ? (e) => e.preventDefault() : undefined}
                    onDrop={canChange ? (e) => drop(e, row, day.date) : undefined}
                  >
                    <RosterCell
                      row={row}
                      day={day}
                      canChange={day.date < today ? canCorrect : canChange}
                      canClear={canCorrect && Boolean(day.override_id) && day.date <= today}
                      editing={editing === `${row.employee_id}|${day.date}`}
                      onEdit={() => setEditing(`${row.employee_id}|${day.date}`)}
                      onDone={() => setEditing(null)}
                      shifts={data.shifts}
                      assign={assign}
                      act={act}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function RosterCell({
  row,
  day,
  canChange,
  editing,
  onEdit,
  onDone,
  shifts,
  assign,
  act,
  canClear = false,
}: {
  row: RosterRow;
  day: RosterDay;
  canChange: boolean;
  canClear?: boolean;
  editing: boolean;
  onEdit: () => void;
  onDone: () => void;
  shifts: Roster["shifts"];
  assign: (employeeId: string, date: string, shiftId: string | null) => void;
  act: (work: () => Promise<unknown>, done: string) => Promise<void>;
}) {
  const label = cellLabel(day) || "—";
  let body: ReactNode;
  if (editing) {
    body = (
      <Select
        autoFocus
        aria-label={`Shift for ${row.employee_name} on ${day.date}`}
        defaultValue=""
        onBlur={onDone}
        onChange={(e) => {
          onDone();
          assign(row.employee_id, day.date, e.target.value === OFF ? null : e.target.value);
        }}
      >
        <option value="" disabled>
          Choose…
        </option>
        <option value={OFF}>Day off</option>
        {shifts.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name}
          </option>
        ))}
      </Select>
    );
  } else if (canChange) {
    body = (
      <button
        type="button"
        draggable
        onDragStart={(e) => e.dataTransfer.setData(DRAG_CELL, `${row.employee_id}|${day.date}`)}
        onClick={onEdit}
        title="Click to change, or drag onto another person's day to swap"
        className="block w-full rounded border border-border px-1 py-0.5 text-center"
      >
        {label}
      </button>
    );
  } else {
    body = <span className="block w-full rounded border border-border px-1 py-0.5 text-center">{label}</span>;
  }
  const change = day.change;
  const overrideId = day.override_id;
  return (
    <div className="min-w-20 space-y-1">
      {body}
      {canClear && overrideId && (
        <button
          type="button"
          className="block w-full text-center underline"
          aria-label={`Clear the correction for ${row.employee_name} on ${day.date}`}
          onClick={() => void act(() => deleteShiftOverride(overrideId), "Correction cleared.")}
        >
          Clear correction
        </button>
      )}
      {change && (
        <div
          className={`rounded px-1 text-center ${change.status === "draft" ? "bg-sky-50 text-sky-800" : "bg-amber-50 text-amber-900"}`}
          data-testid="cell-change"
        >
          {change.status === "draft" ? "Draft" : "Pending"}: {change.shift_name ?? "Day off"}
          {change.status === "pending" && change.can_decide && (
            <span className="ml-1 inline-flex gap-1">
              <button type="button" className="underline" onClick={() => void act(() => decideRosterChange(change.id, true), "Swap approved.")}>
                Approve
              </button>
              <button type="button" className="underline" onClick={() => void act(() => decideRosterChange(change.id, false), "Swap rejected.")}>
                Reject
              </button>
            </span>
          )}
          {canChange && (
            <button type="button" className="ml-1 underline" onClick={() => void act(() => discardRosterChange(change.id), "Change withdrawn.")}>
              Withdraw
            </button>
          )}
        </div>
      )}
    </div>
  );
}
