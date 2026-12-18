import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { listDepartments, listEmployees, listGroups } from "../../hr/api";
import {
  assignRotation,
  deleteRotation,
  getRoster,
  listRotationAssignments,
  listRotations,
  listShifts,
  saveRotation,
  setShiftOverride,
  unassignRotation,
  type RosterDay,
  type RotationDay,
  type ShiftRotation,
} from "../api";
import { useCan } from "../../../app/useCan";

/** WP37: rotations (repeating shift patterns), who they apply to, and the roster grid
 * where one day can be changed for one person. The server resolves every cell. */

const OFF = "__off__";
const RANGE_OPTIONS = [7, 14, 28] as const;

function isoDay(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return isoDay(d);
}

function mondayOf(today: Date): string {
  const d = new Date(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()));
  const back = (d.getUTCDay() + 6) % 7;
  d.setUTCDate(d.getUTCDate() - back);
  return isoDay(d);
}

export function ShiftRosterPage() {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  // Every rotation, assignment and day-override write is time_leave.shifts configure company.
  const canConfigure = useCan("time_leave.shifts", "configure", "company");
  const canSeeGroups = useCan("hr.groups", "view", "company");
  const [notice, setNotice] = useState<string | null>(null);

  const shiftsQuery = useQuery({ queryKey: ["shifts", "all"], queryFn: () => listShifts(1, 100) });
  const rotationsQuery = useQuery({ queryKey: ["shift-rotations"], queryFn: listRotations });
  const assignmentsQuery = useQuery({
    queryKey: ["shift-rotation-assignments"],
    queryFn: listRotationAssignments,
  });
  const employeesQuery = useQuery({
    queryKey: ["employees", "roster-pick"],
    queryFn: () => listEmployees({ is_active: true, limit: 100 }),
  });
  const departmentsQuery = useQuery({
    queryKey: ["departments", "roster-pick"],
    queryFn: () => listDepartments({ limit: 100 }),
  });
  const groupsQuery = useQuery({ queryKey: ["groups", "roster-pick"], queryFn: listGroups, enabled: canSeeGroups });

  const shifts = useMemo(() => shiftsQuery.data?.items ?? [], [shiftsQuery.data]);
  const shiftName = useMemo(
    () => Object.fromEntries(shifts.map((s) => [s.id, s.name])) as Record<string, string>,
    [shifts],
  );
  const rotations = rotationsQuery.data ?? [];

  async function act(work: () => Promise<unknown>, done: string) {
    setError(null);
    setNotice(null);
    try {
      await work();
      setNotice(done);
      await queryClient.invalidateQueries({ queryKey: ["shift-rotations"] });
      await queryClient.invalidateQueries({ queryKey: ["shift-rotation-assignments"] });
      await queryClient.invalidateQueries({ queryKey: ["shift-roster"] });
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <h2 className="text-xl font-semibold">Shift rotation and roster</h2>
        <p className="text-sm text-slate-500 mt-1">
          Use this when people do not work the same shift every day, for example a factory or
          support desk where people work five morning shifts, then get two days off, then
          repeat.
        </p>
        <ol className="mt-4 grid gap-3 md:grid-cols-3 text-sm">
          <li className="settings-card settings-card--indigo">
            <strong className="block text-slate-900">1. Make a rotation</strong>
            <span className="text-slate-600">
              A rotation is the repeating pattern: one entry per day, each a shift or a day
              off. "5 on, 2 off" fills five days with your first shift and two days off; change
              any day after. Shifts come from the Shifts tab.
            </span>
          </li>
          <li className="settings-card settings-card--sky">
            <strong className="block text-slate-900">2. Give it to people</strong>
            <span className="text-slate-600">
              Pick a person, a whole department or a group, and the date that counts as day 1.
              The pattern then repeats from that date. A group is a saved list of people (for
              example two departments together), made in Settings → Workplace → Groups.
            </span>
          </li>
          <li className="settings-card settings-card--amber">
            <strong className="block text-slate-900">3. Check the roster</strong>
            <span className="text-slate-600">
              The roster shows who works what each day. Click a day to change it for one person
              only. A rotation's days off count as that person's weekly offs, and shift
              allowances are paid for each day worked on the shift.
            </span>
          </li>
        </ol>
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

      <RotationEditor
        shifts={shifts}
        shiftName={shiftName}
        rotations={rotations}
        canConfigure={canConfigure}
        onSave={(input, id) => act(() => saveRotation(input, id), "Rotation saved.")}
        onDelete={(id) => act(() => deleteRotation(id), "Rotation deleted.")}
      />

      <section className="settings-card">
        <h3 className="font-semibold mb-1">Who works which rotation</h3>
        <p className="text-sm text-slate-500 mb-4">Step 2: give a rotation to a person, a department or a group.</p>
        {canConfigure && (
        <AssignForm
          canSeeGroups={canSeeGroups}
          rotations={rotations}
          employees={(employeesQuery.data?.items ?? []).map((e) => ({
            id: e.id,
            label: `${e.first_name} ${e.last_name ?? ""}`.trim(),
          }))}
          departments={(departmentsQuery.data?.items ?? []).map((d) => ({ id: d.id, label: d.name }))}
          groups={(groupsQuery.data ?? []).map((g) => ({ id: g.id, label: g.name }))}
          onAssign={(input) => act(() => assignRotation(input), "Rotation assigned.")}
        />
        )}
        <ul className="mt-4 divide-y divide-slate-100">
          {(assignmentsQuery.data ?? []).map((a) => {
            const rotation = rotations.find((r) => r.id === a.rotation_id);
            const who = a.employee_id
              ? (employeesQuery.data?.items ?? []).find((e) => e.id === a.employee_id)
              : undefined;
            const target = a.employee_id
              ? who
                ? `${who.first_name} ${who.last_name ?? ""}`.trim()
                : "An employee"
              : a.department_id
                ? `Department: ${(departmentsQuery.data?.items ?? []).find((d) => d.id === a.department_id)?.name ?? "—"}`
                : `Group: ${(groupsQuery.data ?? []).find((g) => g.id === a.group_id)?.name ?? "—"}`;
            return (
              <li key={a.id} className="flex items-center justify-between py-2 text-sm">
                <span>
                  <strong>{rotation?.name ?? "Rotation"}</strong> · {target} · from{" "}
                  {formatDate(a.anchor_date)}
                  {a.effective_to ? ` to ${formatDate(a.effective_to)}` : ""}
                </span>
                {canConfigure && (
                  <button
                    type="button"
                    className="text-slate-500 hover:underline"
                    onClick={() => act(() => unassignRotation(a.id), "Assignment removed.")}
                  >
                    Remove
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <RosterGrid
        shifts={shifts}
        canConfigure={canConfigure}
        onChange={(employeeId, date, shiftId) =>
          act(
            () => setShiftOverride({ employee_id: employeeId, date, shift_id: shiftId }),
            "Day changed.",
          )
        }
      />
    </div>
  );
}

interface Option {
  id: string;
  label: string;
}

function RotationEditor({
  shifts,
  shiftName,
  rotations,
  canConfigure,
  onSave,
  onDelete,
}: {
  shifts: { id: string; name: string }[];
  shiftName: Record<string, string>;
  rotations: ShiftRotation[];
  canConfigure: boolean;
  onSave: (input: { name: string; pattern: RotationDay[] }, id?: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState<ShiftRotation | null>(null);
  const [name, setName] = useState("");
  const [days, setDays] = useState<RotationDay[]>([]);

  useEffect(() => {
    setName(editing?.name ?? "");
    setDays(editing?.pattern ?? []);
  }, [editing]);

  const first = shifts[0]?.id ?? null;
  function preset(on: number, off: number) {
    if (!first) return;
    setDays([...Array(on).fill(first), ...Array(off).fill(null)]);
  }

  return (
    <section className="settings-card">
      <h3 className="font-semibold mb-1">Rotations</h3>
      {canConfigure && (
        <p className="text-sm text-slate-500 mb-4">
          Step 1: name the pattern, then use a quick start or "Add a day" to build it day by day.
        </p>
      )}
      {shifts.length === 0 && (
        <p className="mb-4 rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-sm text-amber-800">
          There are no shifts yet. Create shifts in the Shifts tab first; a rotation is made of them.
        </p>
      )}
      {rotations.length > 0 && (
        <ul className="mb-4 divide-y divide-slate-100">
          {rotations.map((r) => (
            <li key={r.id} className="flex items-center justify-between py-2 text-sm">
              <span>
                <strong>{r.name}</strong>{" "}
                <span className="text-slate-500">
                  {r.pattern.map((d) => (d ? shiftName[d] ?? "Shift" : "Off")).join(" · ")}
                </span>
              </span>
              {canConfigure && (
              <span className="flex gap-3">
                <button type="button" className="text-indigo-600 hover:underline" onClick={() => setEditing(r)}>
                  Edit
                </button>
                <button type="button" className="text-slate-500 hover:underline" onClick={() => onDelete(r.id)}>
                  Delete
                </button>
              </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {canConfigure && (
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          await onSave({ name, pattern: days }, editing?.id);
          setEditing(null);
          setName("");
          setDays([]);
        }}
      >
        <div className="field">
          <label htmlFor="rotation-name">Rotation name</label>
          <input
            id="rotation-name"
            value={name}
            maxLength={100}
            onChange={(e) => setName(e.target.value)}
            placeholder="For example: 5 mornings, 2 off"
          />
        </div>
        <div className="flex flex-wrap gap-2 text-sm">
          <span className="text-slate-500">Quick start:</span>
          {[
            [5, 2],
            [4, 4],
            [6, 1],
          ].map(([on, off]) => (
            <button
              key={`${on}-${off}`}
              type="button"
              className="rounded-full border border-slate-300 px-3 py-0.5 hover:bg-slate-50"
              onClick={() => preset(on, off)}
            >
              {on} on, {off} off
            </button>
          ))}
        </div>
        <ol className="flex flex-wrap gap-2" aria-label="Rotation days">
          {days.map((d, i) => (
            <li key={i} className="flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-sm">
              <span className="text-slate-400">Day {i + 1}</span>
              <select
                aria-label={`Day ${i + 1}`}
                value={d ?? OFF}
                onChange={(e) => {
                  const next = [...days];
                  next[i] = e.target.value === OFF ? null : e.target.value;
                  setDays(next);
                }}
              >
                <option value={OFF}>Day off</option>
                {shifts.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                aria-label={`Remove day ${i + 1}`}
                className="text-slate-400 hover:text-red-600"
                onClick={() => setDays(days.filter((_, j) => j !== i))}
              >
                ×
              </button>
            </li>
          ))}
        </ol>
        <div className="flex gap-2">
          <button
            type="button"
            className="btn"
            disabled={days.length >= 62}
            onClick={() => setDays([...days, first])}
          >
            Add a day
          </button>
          <button className="btn btn-primary" type="submit" disabled={!name.trim() || days.length === 0}>
            {editing ? "Save rotation" : "Create rotation"}
          </button>
          {editing && (
            <button type="button" className="btn" data-esc-back onClick={() => setEditing(null)}>
              Cancel
            </button>
          )}
        </div>
      </form>
      )}
    </section>
  );
}

function AssignForm({
  canSeeGroups,
  rotations,
  employees,
  departments,
  groups,
  onAssign,
}: {
  canSeeGroups: boolean;
  rotations: ShiftRotation[];
  employees: Option[];
  departments: Option[];
  groups: Option[];
  onAssign: (input: {
    rotation_id: string;
    employee_id?: string;
    department_id?: string;
    group_id?: string;
    anchor_date: string;
    effective_to?: string | null;
  }) => Promise<void>;
}) {
  const [rotationId, setRotationId] = useState("");
  const [kind, setKind] = useState<"employee" | "department" | "group">("employee");
  const [targetId, setTargetId] = useState("");
  const [start, setStart] = useState(() => mondayOf(new Date()));
  const [end, setEnd] = useState("");
  const choices = kind === "employee" ? employees : kind === "department" ? departments : groups;

  return (
    <form
      className="grid gap-3 md:grid-cols-5 items-end"
      onSubmit={(e) => {
        e.preventDefault();
        void onAssign({
          rotation_id: rotationId,
          [`${kind}_id`]: targetId,
          anchor_date: start,
          effective_to: end || null,
        });
      }}
    >
      <div className="field">
        <label htmlFor="assign-rotation">Rotation</label>
        <select id="assign-rotation" value={rotationId} onChange={(e) => setRotationId(e.target.value)}>
          <option value="">{rotations.length === 0 ? "None yet" : "Choose…"}</option>
          {rotations.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="assign-kind">For</label>
        <select
          id="assign-kind"
          value={kind}
          onChange={(e) => {
            setKind(e.target.value as typeof kind);
            setTargetId("");
          }}
        >
          <option value="employee">A person</option>
          <option value="department">A department</option>
          {canSeeGroups && <option value="group">A group</option>}
        </select>
      </div>
      <div className="field">
        <label htmlFor="assign-target">Who</label>
        <select id="assign-target" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
          <option value="">{choices.length === 0 ? "None yet" : "Choose…"}</option>
          {choices.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="assign-start">Day 1 of the pattern</label>
        <input id="assign-start" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="assign-end">Until (optional)</label>
        <input id="assign-end" type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
      </div>
      <div className="md:col-span-5 space-y-2">
        {rotations.length === 0 && (
          <p className="text-sm text-amber-700">No rotations yet: create one in step 1 above first.</p>
        )}
        {choices.length === 0 && (
          <p className="text-sm text-amber-700">
            {kind === "group"
              ? "No groups yet. Create one in Settings → Workplace → Groups (for example, two departments together)."
              : kind === "department"
                ? "No departments yet. Add them in Settings → People → Departments."
                : "No active employees yet."}
          </p>
        )}
        <button className="btn btn-primary" type="submit" disabled={!rotationId || !targetId || !start}>
          Assign rotation
        </button>
      </div>
    </form>
  );
}

const SOURCE_STYLE: Record<string, string> = {
  override: "bg-amber-50 text-amber-800 border-amber-200",
  direct: "bg-sky-50 text-sky-800 border-sky-200",
  rotation: "bg-indigo-50 text-indigo-800 border-indigo-200",
};

function cellLabel(day: RosterDay): string {
  if (day.day_off) return "Off";
  return day.shift_name ?? "—";
}

function RosterGrid({
  shifts,
  canConfigure,
  onChange,
}: {
  shifts: { id: string; name: string }[];
  canConfigure: boolean;
  onChange: (employeeId: string, date: string, shiftId: string | null) => Promise<void>;
}) {
  const [start, setStart] = useState(() => mondayOf(new Date()));
  const [length, setLength] = useState<(typeof RANGE_OPTIONS)[number]>(7);
  const [editing, setEditing] = useState<{ employeeId: string; date: string } | null>(null);
  const end = addDays(start, length - 1);
  const rosterQuery = useQuery({
    queryKey: ["shift-roster", start, end],
    queryFn: () => getRoster(start, end),
  });
  const dates = Array.from({ length }, (_, i) => addDays(start, i));

  return (
    <section className="settings-card">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div>
          <h3 className="font-semibold">Roster</h3>
          <p className="text-sm text-slate-500">Step 3: who works what each day.{canConfigure && " Click a day to change it."}</p>
        </div>
        <div className="roster-controls flex flex-nowrap items-center gap-2 text-sm">
          <button type="button" className="btn" onClick={() => setStart(addDays(start, -length))}>
            ‹ Earlier
          </button>
          <input
            aria-label="Roster from"
            type="date"
            style={{ width: "auto" }}
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
          <select
            aria-label="Roster length"
            style={{ width: "auto" }}
            value={length}
            onChange={(e) => setLength(Number(e.target.value) as (typeof RANGE_OPTIONS)[number])}
          >
            {RANGE_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n === 7 ? "1 week" : n === 14 ? "2 weeks" : "4 weeks"}
              </option>
            ))}
          </select>
          <button type="button" className="btn" onClick={() => setStart(addDays(start, length))}>
            Later ›
          </button>
        </div>
      </div>
      <div className="flex gap-4 text-xs text-slate-500 mb-2">
        <span><span className="inline-block h-2 w-2 rounded-full bg-indigo-400 mr-1" />Rotation</span>
        <span><span className="inline-block h-2 w-2 rounded-full bg-sky-400 mr-1" />Assigned shift</span>
        <span><span className="inline-block h-2 w-2 rounded-full bg-amber-400 mr-1" />Changed for the day</span>
      </div>
      {rosterQuery.isLoading ? (
        <p className="text-slate-400">Loading…</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-xs">
            <thead>
              <tr>
                <th className="sticky left-0 bg-white px-2 py-1 text-left">Employee</th>
                {dates.map((d) => (
                  <th key={d} className="px-1 py-1 font-medium text-slate-500 whitespace-nowrap">
                    {new Date(`${d}T00:00:00Z`).toLocaleDateString(undefined, {
                      weekday: "short",
                      day: "numeric",
                      timeZone: "UTC",
                    })}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(rosterQuery.data?.rows ?? []).map((row) => (
                <tr key={row.employee_id} className="border-t border-slate-100">
                  <td className="sticky left-0 bg-white px-2 py-1 whitespace-nowrap">
                    {row.employee_name}
                    {row.employee_code && <span className="text-slate-400"> · {row.employee_code}</span>}
                  </td>
                  {row.days.map((day) => {
                    const open = editing?.employeeId === row.employee_id && editing.date === day.date;
                    return (
                      <td key={day.date} className="px-1 py-1">
                        {open ? (
                          <select
                            autoFocus
                            aria-label={`Shift for ${row.employee_name} on ${day.date}`}
                            defaultValue={day.day_off ? OFF : day.shift_id ?? ""}
                            onBlur={() => setEditing(null)}
                            onChange={async (e) => {
                              const value = e.target.value;
                              setEditing(null);
                              await onChange(row.employee_id, day.date, value === OFF ? null : value);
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
                          </select>
                        ) : !canConfigure ? (
                          <span
                            className={`block w-full rounded border px-1 py-0.5 text-center ${
                              day.source ? SOURCE_STYLE[day.source] : "border-slate-100 text-slate-300"
                            } ${day.day_off ? "opacity-70" : ""}`}
                          >
                            {cellLabel(day)}
                          </span>
                        ) : (
                          <button
                            type="button"
                            title="Change this day"
                            onClick={() => setEditing({ employeeId: row.employee_id, date: day.date })}
                            className={`w-full rounded border px-1 py-0.5 text-center ${
                              day.source ? SOURCE_STYLE[day.source] : "border-slate-100 text-slate-300"
                            } ${day.day_off ? "opacity-70" : ""}`}
                          >
                            {cellLabel(day)}
                          </button>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
