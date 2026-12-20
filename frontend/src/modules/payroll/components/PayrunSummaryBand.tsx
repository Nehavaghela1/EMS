import { useEffect, useState } from "react";
import { fetchRunSummary, type RunLineTotal, type RunSummary } from "../api/payrunSteps";
import { useMoney } from "../../../shared/hooks/useMoney";
import { parseApiError } from "../../../shared/api/errors";

type MoneyKey = "employee_deposit" | "total_deductions" | "total_contributions" | "total_payroll_cost";

/**
 * Package 8b F2 (spec 8.9): employees with joiner/leaver arrows, calendar days, processed
 * x / y, and Total Payroll Cost = Employee Deposit + Total Deductions + Total
 * Contributions, each with last period's figure beneath (P15: green when this period
 * went up, red when it went down). Deductions and contributions open their breakdown by pay line (8.8).
 */
export function PayrunSummaryBand({ runId, reloadKey = 0 }: { runId: string; reloadKey?: number }) {
  const { money } = useMoney();
  const [summary, setSummary] = useState<RunSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const s = await fetchRunSummary(runId);
        if (!cancelled) setSummary(s ?? null);
      } catch (err) {
        if (!cancelled) setError(parseApiError(err).message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [runId, reloadKey]);

  if (error) {
    return (
      <p role="alert" className="text-sm text-rose-700">
        {error}
      </p>
    );
  }
  if (!summary) return null;
  const { current: cur, previous: prev } = summary;

  function figure(key: MoneyKey, label: string, lines?: RunLineTotal[]) {
    const before = prev ? prev[key] : null;
    const trend =
      before === null ? "none" : Number(cur[key]) > Number(before) ? "up" : Number(cur[key]) < Number(before) ? "down" : "same";
    return (
      <div className="flex flex-col">
        <span className="text-xs text-slate-500">
          {label}
          {lines && (
            <button
              type="button"
              aria-label={`Breakdown of ${label}`}
              aria-expanded={open === label}
              onClick={() => setOpen(open === label ? null : label)}
              className="ml-1 text-slate-400"
            >
              ⓘ
            </button>
          )}
        </span>
        <span className="text-base font-semibold text-slate-900">{money(cur[key])}</span>
        {before !== null && (
          <span
            aria-label={`${label} last period`}
            data-trend={trend}
            className={`text-xs ${trend === "up" ? "text-emerald-600" : trend === "down" ? "text-rose-600" : "text-slate-500"}`}
          >
            {money(before)}
          </span>
        )}
        {lines && open === label && (
          <ul aria-label={`${label} breakdown`} className="mt-1 list-none p-0 text-xs text-slate-700">
            {lines.map((l) => (
              <li key={l.name} className="flex justify-between gap-3">
                <span>{l.name}</span>
                <span>{money(l.amount)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    );
  }

  return (
    <section
      aria-label="Pay run summary"
      className="mb-4 grid gap-4 rounded-lg border border-slate-200 bg-white p-4 md:grid-cols-[auto_auto_auto_1fr]"
    >
      <div className="flex flex-col">
        <span className="text-xs text-slate-500">Total Employees</span>
        <span className="text-base font-semibold text-slate-900">
          {cur.employees}{" "}
          <span aria-label="Joiners" className="text-xs text-emerald-600">
            ↑{cur.joiners}
          </span>{" "}
          <span aria-label="Leavers" className="text-xs text-rose-600">
            ↓{cur.leavers}
          </span>
        </span>
      </div>
      <div className="flex flex-col">
        <span className="text-xs text-slate-500">Calendar Days</span>
        <span className="text-base font-semibold text-slate-900">{cur.calendar_days}</span>
      </div>
      <div className="flex flex-col">
        <span className="text-xs text-slate-500">Payroll Processed</span>
        <span className="text-base font-semibold text-slate-900">
          {cur.processed} / {cur.total}
        </span>
      </div>
      <div aria-label="Total Payroll Cost equation" className="flex flex-wrap items-start gap-3">
        {figure("total_payroll_cost", "Total Payroll Cost")}
        <span className="pt-4 text-lg text-slate-500">=</span>
        {figure("employee_deposit", "Employee Deposit")}
        <span className="pt-4 text-lg text-slate-500">+</span>
        {figure("total_deductions", "Total Deductions", cur.deduction_lines)}
        <span className="pt-4 text-lg text-slate-500">+</span>
        {figure("total_contributions", "Total Contributions", cur.contribution_lines)}
      </div>
    </section>
  );
}

export default PayrunSummaryBand;
