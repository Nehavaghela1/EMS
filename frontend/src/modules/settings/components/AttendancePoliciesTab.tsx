import { useEffect, useMemo, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import {
  listDepartments,
  listEmployees,
  listGroups,
  listPeopleList,
  type GroupListItem,
} from "../../hr/api";
import { listLocations } from "../../identity/api";
import { AttendancePenaltiesCard } from "../../time_leave/components/AttendancePenaltiesCard";
import {
  createAttendancePolicy,
  deleteAttendancePolicy,
  listAttendancePolicies,
  listLeaveTypes,
  settleAttendanceMonth,
  updateAttendancePolicy,
  type AttendancePolicy,
  type AttendancePolicyInput,
  type LeaveType,
  type PolicySystemRole,
  type SettleResult,
} from "../../time_leave/api";

/** Attendance policies (phase 7, package 7.1; targets 7.1b): who gets which rules, and
 * the monthly settlement. A policy applies to one thing: a person, a department, a job
 * role, a level, a location, a system role or a group; none means everyone. */

type TargetKind =
  | "everyone"
  | "employee"
  | "department"
  | "designation"
  | "grade"
  | "location"
  | "user_role"
  | "group";

type TargetField = Exclude<TargetKind, "everyone">;

const TARGET_FIELD: Record<TargetField, keyof AttendancePolicyInput> = {
  employee: "employee_id",
  department: "department_id",
  designation: "designation_id",
  grade: "grade_id",
  location: "location_id",
  user_role: "user_role",
  group: "group_id",
};

const KIND_LABEL: Record<TargetKind, string> = {
  everyone: "Everyone",
  employee: "A person",
  department: "A department",
  designation: "A job role (designation)",
  grade: "A level (grade)",
  location: "A location",
  user_role: "A system role",
  group: "A group",
};

const KIND_SHORT: Record<TargetKind, string> = {
  everyone: "Everyone",
  employee: "Person",
  department: "Department",
  designation: "Job role",
  grade: "Level",
  location: "Location",
  user_role: "System role",
  group: "Group",
};

const ROLE_LABEL: Record<PolicySystemRole, string> = {
  owner: "Owner",
  hr_admin: "HR admin",
  manager: "Manager",
  employee: "Employee",
};

const EMPTY: AttendancePolicyInput = {
  name: "",
  group_id: null,
  employee_id: null,
  department_id: null,
  designation_id: null,
  grade_id: null,
  location_id: null,
  user_role: null,
  priority: 100,
  late_grace_minutes: 0,
  late_marks_per_penalty: 0,
  late_penalty_days: "0",
  short_marks_per_penalty: 0,
  short_penalty_days: "0",
  missed_punch_penalty_days: "0",
  deduct_leave_type_id: null,
};

const DAYS = ["0", "0.5", "1"];

interface Option {
  id: string;
  name: string;
}

function kindOf(p: AttendancePolicyInput): TargetKind {
  for (const [kind, field] of Object.entries(TARGET_FIELD) as [TargetField, keyof AttendancePolicyInput][]) {
    if (p[field] !== null && p[field] !== undefined) return kind;
  }
  return "everyone";
}

function summary(p: AttendancePolicy): string {
  const parts: string[] = [];
  if (p.late_marks_per_penalty && Number(p.late_penalty_days))
    parts.push(`${p.late_marks_per_penalty} late (after ${p.late_grace_minutes} min) = ${Number(p.late_penalty_days)} day`);
  if (p.short_marks_per_penalty && Number(p.short_penalty_days))
    parts.push(`${p.short_marks_per_penalty} short days = ${Number(p.short_penalty_days)} day`);
  if (Number(p.missed_punch_penalty_days)) parts.push(`missed punch = ${Number(p.missed_punch_penalty_days)} day`);
  return parts.length ? parts.join("; ") : "No penalties";
}

const INPUT = "block w-full mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-200";

export function AttendancePoliciesTab() {
  // Create, edit and delete need configure on time_leave.attendance_policies; settling a
  // month (POST /attendance-policies/settle) needs operate. Both company scope.
  const canConfigure = useCan("time_leave.attendance_policies", "configure", "company");
  const canSettle = useCan("time_leave.attendance_policies", "operate", "company");
  const [policies, setPolicies] = useState<AttendancePolicy[] | null>(null);
  const [options, setOptions] = useState<Record<TargetField, Option[]>>({
    employee: [],
    department: [],
    designation: [],
    grade: [],
    location: [],
    user_role: (Object.keys(ROLE_LABEL) as PolicySystemRole[]).map((r) => ({ id: r, name: ROLE_LABEL[r] })),
    group: [],
  });
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [form, setForm] = useState<AttendancePolicyInput>(EMPTY);
  const [kind, setKind] = useState<TargetKind>("everyone");
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const today = new Date();
  const [month, setMonth] = useState(today.getMonth() === 0 ? 12 : today.getMonth());
  const [year, setYear] = useState(today.getMonth() === 0 ? today.getFullYear() - 1 : today.getFullYear());
  const [settled, setSettled] = useState<SettleResult | null>(null);

  async function reload() {
    setPolicies(await listAttendancePolicies());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    const put = (field: TargetField, rows: Option[]) => setOptions((o) => ({ ...o, [field]: rows }));
    listEmployees({ is_active: true, limit: 100 })
      .then((page) =>
        put(
          "employee",
          page.items.map((e) => ({
            id: e.id,
            name: `${e.first_name} ${e.last_name ?? ""}`.trim() + ` (${e.employee_code})`,
          })),
        ),
      )
      .catch(() => put("employee", []));
    listDepartments({ limit: 100 })
      .then((page) => put("department", page.items.map((d) => ({ id: d.id, name: d.name }))))
      .catch(() => put("department", []));
    listPeopleList("designations")
      .then((rows) => put("designation", rows.filter((r) => r.is_active)))
      .catch(() => put("designation", []));
    listPeopleList("grades")
      .then((rows) => put("grade", rows.filter((r) => r.is_active)))
      .catch(() => put("grade", []));
    listLocations()
      .then((rows) => put("location", rows.map((l) => ({ id: l.id, name: l.name }))))
      .catch(() => put("location", []));
    listGroups()
      .then((rows: GroupListItem[]) => put("group", rows.map((g) => ({ id: g.id, name: g.name }))))
      .catch(() => put("group", []));
    listLeaveTypes().then((t) => setLeaveTypes(t.filter((x) => x.is_active))).catch(() => setLeaveTypes([]));
  }, []);

  const appliesTo = useMemo(
    () => (p: AttendancePolicy) => {
      const k = kindOf(p);
      if (k === "everyone") return "Everyone";
      const id = p[TARGET_FIELD[k]] as string;
      const name = options[k].find((o) => o.id === id)?.name ?? "—";
      return `${KIND_SHORT[k]}: ${name}`;
    },
    [options],
  );

  function set<K extends keyof AttendancePolicyInput>(key: K, value: AttendancePolicyInput[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function chooseKind(next: TargetKind) {
    setKind(next);
    setForm((f) => {
      const cleared = { ...f };
      for (const field of Object.values(TARGET_FIELD)) (cleared as Record<string, unknown>)[field] = null;
      return cleared;
    });
  }

  const targetChosen = kind === "everyone" || form[TARGET_FIELD[kind]] !== null;

  async function save() {
    setError(null);
    setStatus(null);
    try {
      const body = { ...form, name: form.name.trim(), priority: Math.min(1000, Math.max(1, form.priority)) };
      if (editing) await updateAttendancePolicy(editing, body);
      else await createAttendancePolicy(body);
      setForm(EMPTY);
      setKind("everyone");
      setEditing(null);
      setStatus("Policy saved.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function remove(id: string) {
    setError(null);
    try {
      await deleteAttendancePolicy(id);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function settle() {
    setError(null);
    try {
      setSettled(await settleAttendanceMonth(year, month));
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  const num = (v: string) => Math.max(0, Number.parseInt(v || "0", 10) || 0);
  const targetList = kind === "everyone" ? [] : options[kind];

  return (
    <div className="space-y-6">
      {error && (
        <p role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-4 py-3">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="text-sm text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-4 py-3">
          {status}
        </p>
      )}

      <section aria-labelledby="ap-list" className="settings-card settings-card--indigo">
        <h2 id="ap-list" className="text-base font-semibold text-slate-900">Attendance policies</h2>
        <p className="text-sm text-slate-600 mt-1 mb-4">
          Each employee gets exactly one policy. A policy for that person wins; otherwise the
          matching policy with the lowest priority number (department, job role, level,
          location, system role or group); the Everyone policy comes last. Each department,
          role, level or person can have only one policy.
        </p>
        {policies === null ? (
          <p className="text-slate-400">Loading…</p>
        ) : policies.length === 0 ? (
          <p className="text-sm text-slate-600">No policies yet.{canConfigure ? " Add one below." : ""}</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="font-medium">Name</th>
                  <th className="font-medium">Applies to</th>
                  <th className="font-medium">Priority</th>
                  <th className="font-medium">Rules</th>
                  {canConfigure && <th />}
                </tr>
              </thead>
              <tbody>
                {policies.map((p) => (
                  <tr key={p.id} className="border-t border-slate-200">
                    <td>{p.name}</td>
                    <td>{appliesTo(p)}</td>
                    <td>{kindOf(p) === "employee" || kindOf(p) === "everyone" ? "—" : p.priority}</td>
                    <td className="text-slate-600">{summary(p)}</td>
                    {canConfigure && (
                    <td className="text-right whitespace-nowrap">
                      <button
                        type="button"
                        aria-label={`Edit ${p.name}`}
                        className="text-indigo-700 hover:underline mr-3"
                        onClick={() => {
                          const { id, ...rest } = p;
                          setEditing(id);
                          setKind(kindOf(rest));
                          setForm(rest);
                        }}
                      >
                        Edit
                      </button>
                      <button type="button" aria-label={`Delete ${p.name}`} className="text-slate-600 hover:underline" onClick={() => remove(p.id)}>
                        Delete
                      </button>
                    </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {canConfigure && (
      <section aria-labelledby="ap-form" className="settings-card">
        <h2 id="ap-form" className="text-base font-semibold text-slate-900 mb-4">
          {editing ? "Edit policy" : "New policy"}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-3xl text-sm">
          <label className="md:col-span-2">
            Name
            <input className={INPUT} value={form.name} onChange={(e) => set("name", e.target.value)} />
          </label>
          <label>
            Applies to
            <select className={INPUT} value={kind} onChange={(e) => chooseKind(e.target.value as TargetKind)}>
              {(Object.keys(KIND_LABEL) as TargetKind[]).map((k) => (
                <option key={k} value={k}>{KIND_LABEL[k]}</option>
              ))}
            </select>
          </label>
          {kind !== "everyone" ? (
            <label>
              {KIND_SHORT[kind]}
              <select
                className={INPUT}
                value={(form[TARGET_FIELD[kind]] as string | null) ?? ""}
                onChange={(e) => set(TARGET_FIELD[kind], (e.target.value || null) as never)}
              >
                <option value="">Choose…</option>
                {targetList.map((o) => (
                  <option key={o.id} value={o.id}>{o.name}</option>
                ))}
              </select>
              {targetList.length === 0 && (
                <span className="block mt-1 text-xs text-amber-700">
                  {kind === "group"
                    ? "No groups yet. Create one in Settings → Workplace → Groups."
                    : "Nothing to choose yet. Add some first."}
                </span>
              )}
            </label>
          ) : (
            <div />
          )}
          {kind !== "everyone" && kind !== "employee" && (
            <label>
              Priority (lower number wins when several match)
              <input type="number" className={INPUT} value={form.priority} onChange={(e) => set("priority", num(e.target.value))} />
            </label>
          )}
          <label>
            Late after (grace minutes)
            <input type="number" className={INPUT} value={form.late_grace_minutes} onChange={(e) => set("late_grace_minutes", num(e.target.value))} />
          </label>
          <label>
            Late marks per penalty
            <input type="number" className={INPUT} value={form.late_marks_per_penalty} onChange={(e) => set("late_marks_per_penalty", num(e.target.value))} />
          </label>
          <label>
            Late penalty (days)
            <select className={INPUT} value={String(Number(form.late_penalty_days))} onChange={(e) => set("late_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Short days per penalty
            <input type="number" className={INPUT} value={form.short_marks_per_penalty} onChange={(e) => set("short_marks_per_penalty", num(e.target.value))} />
          </label>
          <label>
            Short-hours penalty (days)
            <select className={INPUT} value={String(Number(form.short_penalty_days))} onChange={(e) => set("short_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Missed punch penalty (days)
            <select className={INPUT} value={String(Number(form.missed_punch_penalty_days))} onChange={(e) => set("missed_punch_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Take penalties from
            <select className={INPUT} value={form.deduct_leave_type_id ?? ""} onChange={(e) => set("deduct_leave_type_id", e.target.value || null)}>
              <option value="">Loss of pay</option>
              {leaveTypes.map((t) => (<option key={t.id} value={t.id}>{t.name}, then loss of pay</option>))}
            </select>
          </label>
        </div>
        <div className="mt-5 flex gap-2">
          <button
            type="button"
            disabled={!form.name.trim() || !targetChosen}
            onClick={save}
            className="px-4 py-2 bg-indigo-600 text-white text-sm rounded-lg disabled:opacity-50"
          >
            Save policy
          </button>
          {editing && (
            <button
              type="button"
              data-esc-back
              onClick={() => {
                setEditing(null);
                setKind("everyone");
                setForm(EMPTY);
              }}
              className="px-4 py-2 border border-slate-300 text-sm rounded-lg"
            >
              Cancel
            </button>
          )}
        </div>
      </section>
      )}

      {canSettle && (
      <section aria-labelledby="ap-settle" className="settings-card settings-card--amber">
        <h2 id="ap-settle" className="text-base font-semibold text-slate-900">Settle a month</h2>
        <p className="text-sm text-slate-600 mt-1 mb-4">
          Works out every employee's penalties for the month. Settling again first gives back the leave it took.
        </p>
        <div className="flex gap-3 items-end text-sm">
          <label>
            Month
            <input type="number" min={1} max={12} className={`${INPUT} w-20`} value={month} onChange={(e) => setMonth(num(e.target.value))} />
          </label>
          <label>
            Year
            <input type="number" className={`${INPUT} w-28`} value={year} onChange={(e) => setYear(num(e.target.value))} />
          </label>
          <button type="button" onClick={settle} className="px-4 py-2 bg-indigo-600 text-white rounded-lg">
            Settle month
          </button>
        </div>
        {settled && (
          <p role="status" className="mt-3 text-sm text-slate-800">
            {settled.penalties.length} penalt{settled.penalties.length === 1 ? "y" : "ies"} for {settled.employees} employees in {settled.month}/{settled.year}:{" "}
            {settled.penalties.reduce((s, p) => s + Number(p.leave_days), 0)} leave days,{" "}
            {settled.penalties.reduce((s, p) => s + Number(p.lop_days), 0)} loss-of-pay days.
          </p>
        )}
      </section>
      )}

      <AttendancePenaltiesCard refreshKey={settled} />
    </div>
  );
}
