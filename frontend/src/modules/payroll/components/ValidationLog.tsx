import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Can } from "../../../app/Can";
import { parseApiError } from "../../../shared/api/errors";
import { formatDateTime } from "../../../shared/utils/date";
import {
  getPayrollValidationLog,
  overridePayrollValidation,
  refreshPayrollValidationLog,
  type PayrollValidation,
  type PayrollValidationLog,
} from "../api";

/** Where each finding's record is fixed (rule 5: the fix is one click away). */
function recordLink(f: PayrollValidation): string | null {
  switch (f.entity_type) {
    case "leave":
      return "/leaves?status=pending";
    case "attendance":
      return f.employee_id ? `/attendance?employee_id=${f.employee_id}` : "/attendance";
    case "reimbursement":
      return "/payroll/reimbursements";
    case "employee":
      return f.employee_id ? `/employees/${f.employee_id}` : null;
    case "payroll_run":
      return "/payroll/run";
    default:
      return null;
  }
}

/**
 * Package 5: the run gate's validation log. Every finding is listed at once, each a
 * sentence naming the employee and what it blocks. An overridable error can be
 * overridden with a reason and stays listed, marked. The way on to the run is absent
 * while any error is open.
 */
export function ValidationLog({ month, year }: { month: number; year: number }) {
  const [log, setLog] = useState<PayrollValidationLog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      setLog(await refreshPayrollValidationLog(month, year));
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }, [month, year]);

  useEffect(() => {
    let cancelled = false;
    getPayrollValidationLog(month, year)
      .then((l) => !cancelled && setLog(l))
      .catch((err) => !cancelled && setError(parseApiError(err).message));
    return () => {
      cancelled = true;
    };
  }, [month, year]);

  async function override(f: PayrollValidation) {
    setRowErrors((e) => ({ ...e, [f.id]: "" }));
    try {
      await overridePayrollValidation(f.id, reasons[f.id] ?? "");
      setLog(await getPayrollValidationLog(month, year));
    } catch (err) {
      setRowErrors((e) => ({ ...e, [f.id]: parseApiError(err).message }));
    }
  }

  const errors = log?.findings.filter((f) => f.severity === "error") ?? [];
  const warnings = log?.findings.filter((f) => f.severity === "warning") ?? [];

  function row(f: PayrollValidation) {
    const link = recordLink(f);
    return (
      <li key={f.id} className="py-3 flex flex-col gap-1">
        <p className="m-0 text-sm text-slate-900">{f.message}</p>
        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
          {link ? <Link to={link}>Open the record</Link> : null}
          {f.overridden_at ? (
            <span>
              Overridden on {formatDateTime(f.overridden_at)}: {f.override_reason}
            </span>
          ) : f.is_overridable ? (
            <span>Can be overridden</span>
          ) : null}
        </div>
        {f.severity === "error" && f.is_overridable && !f.overridden_at ? (
          <Can k="payroll.runs" level="operate" scope="company">
            <div className="flex items-center gap-2">
              <input
                aria-label={`Reason to override: ${f.message}`}
                className="flex-1 border border-slate-300 rounded-md px-2 py-1 text-sm"
                value={reasons[f.id] ?? ""}
                onChange={(e) => setReasons((r) => ({ ...r, [f.id]: e.target.value }))}
              />
              <button
                type="button"
                className="px-3 py-1 border border-slate-300 rounded-md text-sm"
                onClick={() => void override(f)}
              >
                Override
              </button>
            </div>
            {rowErrors[f.id] ? (
              <p role="alert" className="m-0 text-xs text-red-700">
                {rowErrors[f.id]}
              </p>
            ) : null}
          </Can>
        ) : null}
      </li>
    );
  }

  return (
    <section aria-labelledby="vl-title" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 id="vl-title" className="text-base font-semibold text-slate-900 m-0">
          Validation log
        </h2>
        <button
          type="button"
          className="px-3 py-2 border border-slate-300 rounded-md text-sm"
          disabled={busy}
          onClick={() => void refresh()}
        >
          {busy ? "Checking…" : "Run the checks"}
        </button>
      </div>
      {error ? (
        <p role="alert" className="m-0 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {!log ? (
        <p role="status" className="text-slate-400">
          Loading…
        </p>
      ) : log.findings.length === 0 ? (
        <p className="m-0 text-sm text-slate-600">Nothing found for this month. Run the checks to look again.</p>
      ) : (
        <>
          <h3 className="m-0 text-sm font-semibold text-red-800">Errors ({errors.length})</h3>
          <ul aria-label="Errors" className="m-0 p-0 list-none divide-y divide-slate-200 border-y border-slate-200">
            {errors.map(row)}
          </ul>
          <h3 className="m-0 text-sm font-semibold text-amber-800">Warnings ({warnings.length})</h3>
          <ul aria-label="Warnings" className="m-0 p-0 list-none divide-y divide-slate-200 border-y border-slate-200">
            {warnings.map(row)}
          </ul>
        </>
      )}
      {log?.can_run ? (
        <Link to="/payroll/run" className="self-start px-3 py-2 rounded-md bg-indigo-600 text-white text-sm">
          Continue to the pay run
        </Link>
      ) : null}
    </section>
  );
}
