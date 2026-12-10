import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { listGroups, type GroupListItem } from "../../hr/api";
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
  type SettleResult,
} from "../../time_leave/api";

/** Attendance policies (phase 7, package 7.1): who gets which rules, and the monthly settlement. */

const EMPTY: AttendancePolicyInput = {
  name: "",
  group_id: null,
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

function summary(p: AttendancePolicy): string {
  const parts: string[] = [];
  if (p.late_marks_per_penalty && Number(p.late_penalty_days))
    parts.push(`${p.late_marks_per_penalty} late (after ${p.late_grace_minutes} min) = ${Number(p.late_penalty_days)} day`);
  if (p.short_marks_per_penalty && Number(p.short_penalty_days))
    parts.push(`${p.short_marks_per_penalty} short days = ${Number(p.short_penalty_days)} day`);
  if (Number(p.missed_punch_penalty_days)) parts.push(`missed punch = ${Number(p.missed_punch_penalty_days)} day`);
  return parts.length ? parts.join("; ") : "No penalties";
}

export function AttendancePoliciesTab() {
  const [policies, setPolicies] = useState<AttendancePolicy[] | null>(null);
  const [groups, setGroups] = useState<GroupListItem[]>([]);
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [form, setForm] = useState<AttendancePolicyInput>(EMPTY);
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
    listGroups().then(setGroups).catch(() => setGroups([]));
    listLeaveTypes().then((t) => setLeaveTypes(t.filter((x) => x.is_active))).catch(() => setLeaveTypes([]));
  }, []);

  const groupName = (id: string | null) => (id ? groups.find((g) => g.id === id)?.name ?? "A group" : "Everyone");

  function set<K extends keyof AttendancePolicyInput>(key: K, value: AttendancePolicyInput[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function save() {
    setError(null);
    setStatus(null);
    try {
      const body = { ...form, name: form.name.trim() };
      if (editing) await updateAttendancePolicy(editing, body);
      else await createAttendancePolicy(body);
      setForm(EMPTY);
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

  return (
    <div>
      {error && (
        <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
          {status}
        </p>
      )}
      <section aria-labelledby="ap-list" className="mb-8">
        <h2 id="ap-list" className="text-base font-semibold text-slate-900">Attendance policies</h2>
        <p className="text-sm text-slate-500 mb-2">
          Each employee gets the first policy, by priority, whose group they are in; the everyone policy comes last.
        </p>
        {policies === null ? (
          <p className="text-slate-400">Loading…</p>
        ) : policies.length === 0 ? (
          <p className="text-sm text-slate-600">No policies yet. Add one below.</p>
        ) : (
          <table className="w-full text-left text-sm border-t border-slate-200">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Name</th>
                <th className="py-2 pr-4 font-medium">Applies to</th>
                <th className="py-2 pr-4 font-medium">Rules</th>
                <th className="py-2" />
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.id} className="border-t border-slate-200">
                  <td className="py-2 pr-4">{p.name}</td>
                  <td className="py-2 pr-4">{groupName(p.group_id)}</td>
                  <td className="py-2 pr-4 text-slate-600">{summary(p)}</td>
                  <td className="py-2 text-right whitespace-nowrap">
                    <button
                      type="button"
                      aria-label={`Edit ${p.name}`}
                      className="text-indigo-700 hover:underline mr-3"
                      onClick={() => {
                        const { id, ...rest } = p;
                        setEditing(id);
                        setForm(rest);
                      }}
                    >
                      Edit
                    </button>
                    <button type="button" aria-label={`Delete ${p.name}`} className="text-slate-600 hover:underline" onClick={() => remove(p.id)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section aria-labelledby="ap-form" className="mb-8">
        <h2 id="ap-form" className="text-base font-semibold text-slate-900 mb-2">
          {editing ? "Edit policy" : "New policy"}
        </h2>
        <div className="grid grid-cols-2 gap-3 max-w-2xl text-sm">
          <label>
            Name
            <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.name} onChange={(e) => set("name", e.target.value)} />
          </label>
          <label>
            Applies to
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.group_id ?? ""} onChange={(e) => set("group_id", e.target.value || null)}>
              <option value="">Everyone</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </select>
          </label>
          <label>
            Priority
            <input type="number" className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.priority} onChange={(e) => set("priority", num(e.target.value) || 1)} />
          </label>
          <label>
            Late after (grace minutes)
            <input type="number" className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.late_grace_minutes} onChange={(e) => set("late_grace_minutes", num(e.target.value))} />
          </label>
          <label>
            Late marks per penalty
            <input type="number" className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.late_marks_per_penalty} onChange={(e) => set("late_marks_per_penalty", num(e.target.value))} />
          </label>
          <label>
            Late penalty (days)
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={String(Number(form.late_penalty_days))} onChange={(e) => set("late_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Short days per penalty
            <input type="number" className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.short_marks_per_penalty} onChange={(e) => set("short_marks_per_penalty", num(e.target.value))} />
          </label>
          <label>
            Short-hours penalty (days)
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={String(Number(form.short_penalty_days))} onChange={(e) => set("short_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Missed punch penalty (days)
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={String(Number(form.missed_punch_penalty_days))} onChange={(e) => set("missed_punch_penalty_days", e.target.value)}>
              {DAYS.map((d) => (<option key={d} value={d}>{d}</option>))}
            </select>
          </label>
          <label>
            Take penalties from
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.deduct_leave_type_id ?? ""} onChange={(e) => set("deduct_leave_type_id", e.target.value || null)}>
              <option value="">Loss of pay</option>
              {leaveTypes.map((t) => (<option key={t.id} value={t.id}>{t.name}, then loss of pay</option>))}
            </select>
          </label>
        </div>
        <div className="mt-3 flex gap-2">
          <button type="button" disabled={!form.name.trim()} onClick={save} className="px-4 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50">
            Save policy
          </button>
          {editing && (
            <button type="button" onClick={() => { setEditing(null); setForm(EMPTY); }} className="px-4 py-2 border border-slate-300 text-sm rounded-md">
              Cancel
            </button>
          )}
        </div>
      </section>

      <section aria-labelledby="ap-settle">
        <h2 id="ap-settle" className="text-base font-semibold text-slate-900">Settle a month</h2>
        <p className="text-sm text-slate-500 mb-2">
          Works out every employee's penalties for the month. Settling again first gives back the leave it took.
        </p>
        <div className="flex gap-2 items-end text-sm">
          <label>
            Month
            <input type="number" min={1} max={12} className="block w-20 border border-slate-300 rounded-md px-2 py-1" value={month} onChange={(e) => setMonth(num(e.target.value))} />
          </label>
          <label>
            Year
            <input type="number" className="block w-24 border border-slate-300 rounded-md px-2 py-1" value={year} onChange={(e) => setYear(num(e.target.value))} />
          </label>
          <button type="button" onClick={settle} className="px-4 py-2 bg-indigo-600 text-white rounded-md">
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
    </div>
  );
}
