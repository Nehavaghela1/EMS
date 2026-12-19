import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Drawer } from "../../../shared/ui/Drawer";
import { parseApiError } from "../../../shared/api/errors";
import { getPayrollReadiness, type ReadinessCheck } from "../api";
import {
  fetchEmployeeCompare,
  fetchNetSalaryReview,
  type CompareItemRow,
  type NetSalaryReviewRow,
} from "../api/payrunSteps";

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];

function periodLabel(year: number, month: number): string {
  return `${MONTHS[month - 1]}-${year}`;
}

function previousPeriod(year: number, month: number): string {
  return month === 1 ? periodLabel(year - 1, 12) : periodLabel(year, month - 1);
}

/** P44: each readiness finding is a route to the screen that fixes it, never a description. */
function fixLink(key: string, employeeId: string | null): { label: string; to: string } {
  const profile = employeeId ? `/employees/${employeeId}` : "/employees";
  const attendance = employeeId ? `/attendance?employee_id=${employeeId}` : "/attendance";
  switch (key) {
    case "pending_leaves":
      return { label: "Approve pending leave", to: "/leaves?status=pending" };
    case "pending_regularizations":
      return { label: "Review regularization", to: "/approvals" };
    case "attendance_not_settled":
      return { label: "Settle attendance", to: attendance };
    case "unresolved_attendance":
      return { label: "Resolve attendance", to: attendance };
    case "pending_reimbursements":
      return { label: "Review reimbursement", to: "/payroll/reimbursements" };
    case "exits_without_fnf":
      return { label: "Settle full & final", to: "/payroll/fnf" };
    case "missing_salary":
      return { label: "Add salary", to: profile };
    case "missing_bank_details":
      return { label: "Add bank details", to: profile };
    case "auto_lines":
      return { label: "Review automatic pay lines", to: "/payroll/inputs" };
    case "previous_run_open":
      return { label: "Finish the previous run", to: "/payroll/run" };
    case "statutory_rates_missing":
      return { label: "Check statutory settings", to: "/settings/payroll" };
    default:
      return { label: "Open", to: profile };
  }
}

interface Unprocessed {
  employeeId: string | null;
  name: string;
  status: "Blocked" | "Warning";
  message: string;
  links: { label: string; to: string }[];
}

function unprocessedRows(checks: ReadinessCheck[]): Unprocessed[] {
  const byEmployee = new Map<string, Unprocessed>();
  for (const check of checks) {
    if (check.severity === "off") continue;
    for (const item of check.items) {
      const key = item.employee_id ?? `company:${check.key}`;
      const row =
        byEmployee.get(key) ??
        ({
          employeeId: item.employee_id,
          name: item.employee_name ?? "Company",
          status: "Warning",
          message: item.detail,
          links: [],
        } as Unprocessed);
      if (check.severity === "block") row.status = "Blocked";
      row.links.push(fixLink(check.key, item.employee_id));
      byEmployee.set(key, row);
    }
  }
  return [...byEmployee.values()];
}

export interface ReviewAllEmployeesModalProps {
  open: boolean;
  runId: string;
  year: number;
  month: number;
  names: Record<string, string>;
  onClose: () => void;
}

/** Package 8b F4 (spec 8.11, P41–P44): Net Salary Review, then Unprocessed Salaries. */
export function ReviewAllEmployeesModal({
  open,
  runId,
  year,
  month,
  names,
  onClose,
}: ReviewAllEmployeesModalProps) {
  const [step, setStep] = useState<1 | 2>(1);
  const [review, setReview] = useState<NetSalaryReviewRow[]>([]);
  const [checks, setChecks] = useState<ReadinessCheck[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [openLogs, setOpenLogs] = useState<string | null>(null);
  const [compareFor, setCompareFor] = useState<string | null>(null);
  const [compareRows, setCompareRows] = useState<CompareItemRow[]>([]);

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setError(null);
    let cancelled = false;
    fetchNetSalaryReview(runId)
      .then((rows) => !cancelled && setReview(rows))
      .catch((err) => !cancelled && setError(parseApiError(err).message));
    getPayrollReadiness(month, year)
      .then((r) => !cancelled && setChecks(r?.checks ?? []))
      .catch((err) => !cancelled && setError(parseApiError(err).message));
    return () => {
      cancelled = true;
    };
  }, [open, runId, month, year]);

  const unprocessed = useMemo(() => unprocessedRows(checks), [checks]);
  const prevLabel = previousPeriod(year, month);
  const thisLabel = periodLabel(year, month);

  async function openCompare(employeeId: string) {
    setCompareFor(employeeId);
    setCompareRows([]);
    try {
      setCompareRows(await fetchEmployeeCompare(runId, employeeId));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Review all employees: ${thisLabel}`}
        className="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-lg bg-white shadow-xl"
      >
        <header className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
          <h2 className="m-0 text-base font-semibold text-slate-900">
            Review all employees: {thisLabel}
          </h2>
          <ol className="m-0 flex list-none gap-4 p-0 text-sm">
            <li className={step === 1 ? "font-semibold text-indigo-700" : "text-slate-500"}>
              1 Net Salary Review
            </li>
            <li className={step === 2 ? "font-semibold text-indigo-700" : "text-slate-500"}>
              2 Unprocessed Salaries
            </li>
          </ol>
        </header>

        <div className="overflow-auto px-5 py-4">
          {error && (
            <p role="alert" className="mb-3 text-sm text-rose-700">
              {error}
            </p>
          )}
          {step === 1 ? (
            <>
              <p className="mb-3 rounded bg-slate-50 px-3 py-2 text-xs text-slate-600">
                View employee-wise comparison of current months&apos; salary and other components
                with previous months&apos;, including reason of change in amount (if any).
              </p>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-slate-500">
                    <th>Employee</th>
                    <th colSpan={3}>{prevLabel}</th>
                    <th colSpan={3}>{thisLabel}</th>
                    <th>% Change</th>
                    <th>Reason</th>
                    <th>Details</th>
                  </tr>
                  <tr className="text-left text-xs text-slate-400">
                    <th />
                    <th>Gross Pay</th>
                    <th>Payable Days</th>
                    <th>LOP Days</th>
                    <th>Gross Pay</th>
                    <th>Payable Days</th>
                    <th>LOP Days</th>
                    <th />
                    <th />
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {review.map((r) => (
                    <tr key={r.employee_id} className="border-t border-slate-100">
                      <td>{names[r.employee_id] ?? r.employee_id}</td>
                      <td>{r.previous_gross}</td>
                      <td>{r.previous_payable_days}</td>
                      <td>{r.previous_lop_days}</td>
                      <td>{r.current_gross}</td>
                      <td>{r.current_payable_days}</td>
                      <td>{r.current_lop_days}</td>
                      <td>{r.percent_change}%</td>
                      <td>{r.reasons.join(", ")}</td>
                      <td>
                        <button
                          type="button"
                          className="text-indigo-700 underline"
                          onClick={() => void openCompare(r.employee_id)}
                        >
                          View Detail
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <>
              <p className="mb-3 rounded bg-slate-50 px-3 py-2 text-xs text-slate-600">
                Employees whose salaries can&apos;t be processed due to missing data, or any other
                discrepancies will be displayed below. Admins are required to add the missing data,
                or fix the discrepancies, before they can successfully run payroll for such
                employees.
              </p>
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-slate-500">
                    <th>Employee</th>
                    <th>Month Name</th>
                    <th>Status</th>
                    <th>Error Message</th>
                    <th>Logs</th>
                  </tr>
                </thead>
                <tbody>
                  {unprocessed.map((u) => {
                    const key = u.employeeId ?? u.name;
                    return (
                      <tr key={key} className="border-t border-slate-100 align-top">
                        <td>{u.name}</td>
                        <td>{thisLabel}</td>
                        <td>{u.status}</td>
                        <td>{u.message}</td>
                        <td>
                          <button
                            type="button"
                            className="text-indigo-700 underline"
                            onClick={() => setOpenLogs(openLogs === key ? null : key)}
                          >
                            {u.links.length} {u.links.length === 1 ? "Warning" : "Warnings"}
                          </button>
                          {openLogs === key && (
                            <ul className="mt-1 list-none p-0">
                              {u.links.map((l) => (
                                <li key={l.label}>
                                  <Link to={l.to}>{l.label}</Link>
                                </li>
                              ))}
                            </ul>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </>
          )}
        </div>

        <footer className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3">
          {step === 2 && (
            <button type="button" className="rounded border px-3 py-1.5 text-sm" onClick={() => setStep(1)}>
              Back
            </button>
          )}
          {step === 1 && (
            <button
              type="button"
              className="rounded bg-indigo-600 px-3 py-1.5 text-sm text-white"
              onClick={() => setStep(2)}
            >
              Continue
            </button>
          )}
          <button type="button" className="rounded border px-3 py-1.5 text-sm" onClick={onClose}>
            Close
          </button>
        </footer>
      </div>

      <Drawer
        open={compareFor !== null}
        onClose={() => setCompareFor(null)}
        title={`COMPARE — ${compareFor ? (names[compareFor] ?? compareFor) : ""} — ${prevLabel} & ${thisLabel}`}
      >
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-slate-500">
              <th>Pay Item</th>
              <th>{prevLabel}</th>
              <th>{thisLabel}</th>
              <th>Change</th>
              <th>Change %</th>
            </tr>
          </thead>
          <tbody>
            {compareRows.map((c) => (
              <tr key={`${c.kind}:${c.name}`} className="border-t border-slate-100">
                <td>{c.name}</td>
                <td>{c.previous_amount}</td>
                <td>{c.current_amount}</td>
                <td>{c.change}</td>
                <td>{c.change_percent}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Drawer>
    </div>
  );
}

export default ReviewAllEmployeesModal;
