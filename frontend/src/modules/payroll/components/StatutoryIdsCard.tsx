import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  getEmployeeStatutoryIds,
  updateEmployeeStatutoryIds,
  type EmployeeStatutoryIds,
} from "../api";

/**
 * WP44: an employee's statutory numbers (India: UAN, PF member ID, ESI IP number), on the
 * employee's Salary tab. The country decides which numbers exist and their format; the
 * server checks both and refuses a number another employee already has.
 */
export function StatutoryIdsCard({ employeeId, canEdit }: { employeeId: string; canEdit: boolean }) {
  const [data, setData] = useState<EmployeeStatutoryIds | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getEmployeeStatutoryIds(employeeId)
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((err) => {
        if (!cancelled) setError(parseApiError(err).message);
      });
    return () => {
      cancelled = true;
    };
  }, [employeeId]);

  if (data && data.fields.length === 0) return null;

  function startEditing() {
    if (!data) return;
    setDraft(Object.fromEntries(data.fields.map((f) => [f.key, f.value ?? ""])));
    setEditing(true);
    setStatus(null);
    setError(null);
  }

  async function save() {
    if (!data) return;
    const changes: Record<string, string | null> = {};
    for (const f of data.fields) {
      const next = (draft[f.key] ?? "").replace(/\s+/g, "").toUpperCase();
      if (next !== (f.value ?? "")) changes[f.key] = next || null;
    }
    if (Object.keys(changes).length === 0) {
      setEditing(false);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      setData(await updateEmployeeStatutoryIds(employeeId, changes));
      setEditing(false);
      setStatus("Statutory numbers saved.");
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="statutory-ids-title" className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between gap-3 mb-3">
        <div>
          <h3 id="statutory-ids-title" className="text-base font-semibold text-slate-900">
            Statutory numbers
          </h3>
          <p className="text-sm text-slate-500">Printed on payslips and statutory filings.</p>
        </div>
        {canEdit && data && !editing && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={startEditing}>
            Edit
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700 border border-red-200 rounded-md px-3 py-2">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="mb-3 text-sm text-slate-700">
          {status}
        </p>
      )}
      {!data ? (
        !error && <p className="text-sm text-slate-400">Loading…</p>
      ) : editing ? (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {data.fields.map((f) => (
            <label key={f.key} className="text-sm text-slate-700 flex flex-col gap-1">
              {f.label}
              <input
                type="text"
                value={draft[f.key] ?? ""}
                onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })}
                title={f.hint}
                autoComplete="off"
                className="border border-slate-300 rounded-md px-2.5 py-1.5 text-sm uppercase"
              />
            </label>
          ))}
          <div className="sm:col-span-3 flex gap-2">
            <button type="button" className="btn btn-primary btn-sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)} disabled={saving}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <dl className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {data.fields.map((f) => (
            <div key={f.key}>
              <dt className="text-xs text-slate-500">{f.label}</dt>
              <dd className="text-sm font-medium text-slate-900">{f.value ?? "Not recorded"}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
