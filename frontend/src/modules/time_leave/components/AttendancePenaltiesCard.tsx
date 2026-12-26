import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { listAttendancePenalties, type AttendancePenalty } from "../api";

const KIND_LABEL: Record<AttendancePenalty["kind"], string> = {
  late: "Late arrivals",
  short_hours: "Short days",
  missed_punch: "Missed punches",
};

function lastMonth(): string {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

/**
 * Who was penalised in a settled month, and how (package 25 phase 3, finding 26). HR
 * persona: the route needs time_leave.attendance_policies view company, the same as the
 * screen this sits on. A month nobody settled yet shows an empty state, not a blank table.
 * `refreshKey` changes after "Settle month" so the list follows the new settlement.
 */
export function AttendancePenaltiesCard({ refreshKey }: { refreshKey?: unknown }) {
  const [period, setPeriod] = useState(lastMonth());
  const [rows, setRows] = useState<AttendancePenalty[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const [y, m] = period.split("-").map(Number);
    if (!y || !m) return;
    let live = true;
    setError(null);
    setRows(null);
    listAttendancePenalties(y, m)
      .then((r) => live && setRows(r))
      .catch((err: unknown) => live && setError(parseApiError(err).message));
    return () => {
      live = false;
    };
  }, [period, refreshKey]);

  return (
    <section aria-labelledby="ap-penalties" className="settings-card">
      <div className="flex items-end justify-between gap-3 flex-wrap">
        <div>
          <h2 id="ap-penalties" className="text-base font-semibold text-slate-900">
            Penalties
          </h2>
          <p className="text-sm text-slate-600 mt-1">Each person's penalties from a settled month.</p>
        </div>
        <label className="text-sm">
          Penalty month
          <input
            type="month"
            className="block mt-1 border border-slate-300 rounded-lg px-3 py-2 bg-white"
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {rows === null && !error && <p className="mt-3 text-sm text-slate-500">Loading…</p>}
      {rows !== null && rows.length === 0 && (
        <p className="mt-3 text-sm text-slate-600">
          No penalties for this month. Either nobody broke a rule, or the month is not settled yet.
        </p>
      )}
      {rows !== null && rows.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1">Employee</th>
              <th>Rule</th>
              <th>Marks</th>
              <th>Dates</th>
              <th>Days</th>
              <th>From leave</th>
              <th>Loss of pay</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={`${p.employee_id}-${p.kind}`} className="border-t border-slate-100">
                <td className="py-1">
                  {p.employee_name ?? "Former employee"}
                  {p.employee_code && <span className="text-slate-500"> · {p.employee_code}</span>}
                </td>
                <td>{KIND_LABEL[p.kind] ?? p.kind}</td>
                <td>{p.marks}</td>
                <td>{p.dates.map((d) => formatDate(d)).join(", ")}</td>
                <td>{Number(p.days)}</td>
                <td>{Number(p.leave_days)}</td>
                <td>{Number(p.lop_days)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
