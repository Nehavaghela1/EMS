import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { getEmployeePfSettings, updateEmployeePfSettings, type EmployeePfSettings } from "../api";

type WageRule = "" | "actual" | "restricted";

/**
 * Package 25 (finding 6): one employee's provident-fund settings, on the employee's Salary
 * tab. HR (payroll.salary operate) may exclude the person from PF or give them their own
 * PF wage rule; "Company setting" follows Payroll setup. The pay run reads both.
 */
export function EmployeePfSettingsCard({ employeeId, canEdit }: { employeeId: string; canEdit: boolean }) {
  const [data, setData] = useState<EmployeePfSettings | null>(null);
  const [exempt, setExempt] = useState(false);
  const [rule, setRule] = useState<WageRule>("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getEmployeePfSettings(employeeId)
      .then((d) => {
        if (cancelled) return;
        setData(d);
        setExempt(d.pf_exempt);
        setRule(d.pf_wage_rule ?? "");
      })
      .catch((err) => {
        if (!cancelled) setError(parseApiError(err).message);
      });
    return () => {
      cancelled = true;
    };
  }, [employeeId]);

  const changed = data !== null && (exempt !== data.pf_exempt || rule !== (data.pf_wage_rule ?? ""));

  async function save() {
    setSaving(true);
    setError(null);
    setStatus(null);
    try {
      const next = await updateEmployeePfSettings(employeeId, { pf_exempt: exempt, pf_wage_rule: rule || null });
      setData(next);
      setStatus("Provident fund settings saved. The next pay run uses them.");
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="pf-settings-title" className="rounded-xl border border-slate-200 bg-white p-5">
      <h3 id="pf-settings-title" className="text-base font-semibold text-slate-900">
        Provident fund
      </h3>
      <p className="mb-3 text-sm text-slate-500">This person's own PF settings. Left alone, Payroll setup decides.</p>
      {data && (
        <div className="space-y-3 text-sm">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={exempt}
              disabled={!canEdit}
              onChange={(e) => setExempt(e.target.checked)}
            />
            Excluded from provident fund
          </label>
          <label className="block text-slate-700">
            PF wage rule
            <select
              className="mt-1 block rounded border border-slate-300 px-2 py-1"
              value={rule}
              disabled={!canEdit || exempt}
              onChange={(e) => setRule(e.target.value as WageRule)}
            >
              <option value="">Company setting (Payroll setup)</option>
              <option value="actual">On the full PF wage</option>
              <option value="restricted">Capped at the statutory ceiling</option>
            </select>
          </label>
          {canEdit && (
            <button type="button" className="btn btn-primary btn-sm" disabled={!changed || saving} onClick={save}>
              {saving ? "Saving…" : "Save"}
            </button>
          )}
        </div>
      )}
      {status && <p className="mt-2 text-sm text-emerald-700">{status}</p>}
      {error && (
        <p role="alert" className="mt-2 text-sm text-rose-700">
          {error}
        </p>
      )}
    </section>
  );
}
