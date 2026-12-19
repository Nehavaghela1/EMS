import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { getFnFSettlement, listFnFCases, type FnFCase, type FnFSettlement } from "../../hr/api";
import { parseApiError } from "../../../shared/api/errors";
import { useMoney } from "../../../shared/hooks/useMoney";
import { formatDate } from "../../../shared/utils/date";
import { FinalSettlementDownloadButton } from "../components/PayrollLetters";

/** Full and final settlement (package 5, fixes 2–5): only people in a notice period
 * are listed; choosing one opens their statement. Every amount is the server's. */
export function FnFPage() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("employee");
  const cases = useQuery({ queryKey: ["fnf-cases"], queryFn: listFnFCases });
  const current = cases.data?.find((c) => c.id === selected) ?? null;

  return (
    <div className="w-full grid gap-4" style={{ gridTemplateColumns: "minmax(260px, 1fr) minmax(0, 2.4fr)" }}>
      <section className="card p-0" aria-label="People in a notice period">
        <h2 className="text-base font-semibold px-4 pt-4 pb-2">People in a notice period</h2>
        {cases.isLoading && <p className="px-4 pb-4 text-muted">Loading…</p>}
        {cases.isError && (
          <p role="alert" className="px-4 pb-4 text-red-700">
            {parseApiError(cases.error).message}
          </p>
        )}
        {cases.data && cases.data.length === 0 && (
          <p className="px-4 pb-4 text-muted">Nobody is serving notice. A settlement appears here once an exit is approved.</p>
        )}
        <ul>
          {cases.data?.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                aria-current={c.id === selected ? "true" : undefined}
                onClick={() => setParams({ employee: c.id })}
                className={`w-full text-left px-4 py-3 border-t ${c.id === selected ? "bg-slate-100" : ""}`}
              >
                <span className="block font-medium">
                  {c.name} <span className="text-muted">({c.employee_code})</span>
                </span>
                <span className="block text-xs text-muted">
                  {c.department_name ?? "No department"} · last day {formatDate(c.last_working_date)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="card" aria-label="Settlement statement">
        {current ? <Statement person={current} /> : <p className="text-muted">Choose a person to open their settlement statement.</p>}
      </section>
    </div>
  );
}

function Statement({ person }: { person: FnFCase }) {
  const { money } = useMoney();
  const fnf = useQuery({ queryKey: ["fnf", person.id], queryFn: () => getFnFSettlement(person.id) });

  return (
    <div>
      <div className="row-between mb-3">
        <div>
          <h2 className="text-lg font-semibold mb-0">{person.name}</h2>
          <p className="text-sm text-muted">
            Last working day {formatDate(person.last_working_date)}
            {person.separation_type ? ` · ${person.separation_type}` : ""}
          </p>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <Link to={`/employees/${person.id}`} className="btn btn-ghost btn-sm">
            Open profile
          </Link>
          {fnf.data && <FinalSettlementDownloadButton employeeId={person.id} employeeName={person.name} />}
        </div>
      </div>

      <ul className="flex gap-3 text-sm mb-4" aria-label="Clearances">
        <li>IT: {person.it_clearance ? "cleared" : "pending"}</li>
        <li>HR: {person.hr_clearance ? "cleared" : "pending"}</li>
        <li>Finance: {person.finance_clearance ? "cleared" : "pending"}</li>
      </ul>

      {fnf.isLoading && <p className="text-muted">Working out the settlement…</p>}
      {fnf.isError && (
        <p role="alert" className="text-red-700">
          {parseApiError(fnf.error).message}
        </p>
      )}
      {fnf.data && <Lines data={fnf.data} money={money} />}
    </div>
  );
}

function Lines({ data, money }: { data: FnFSettlement; money: (v: unknown) => string }) {
  const earnings: [string, FnFSettlement[keyof FnFSettlement]][] = [
    [`Unpaid salary (${data.unpaid_salary_days} days)`, data.unpaid_salary_amount],
    [`Leave encashment (${data.encashable_leave_days} days)`, data.leave_encashment_amount],
    ["Severance", data.severance_pay],
    ["Pending reimbursements", data.pending_reimbursements],
    ["Gratuity and bonus", data.gratuity_bonus],
  ];
  const deductions: [string, FnFSettlement[keyof FnFSettlement]][] = [
    [`Notice recovery (${data.notice_recovery_days} days)`, data.notice_recovery_amount],
    ["Asset deductions", data.asset_deductions],
  ];
  return (
    <table className="w-full text-sm">
      <tbody>
        <tr>
          <th colSpan={2} className="text-left pt-2">Earnings</th>
        </tr>
        {earnings.map(([label, v]) => (
          <tr key={label}>
            <td>{label}</td>
            <td className="text-right">{money(v)}</td>
          </tr>
        ))}
        <tr>
          <th colSpan={2} className="text-left pt-3">Deductions</th>
        </tr>
        {deductions.map(([label, v]) => (
          <tr key={label}>
            <td>{label}</td>
            <td className="text-right">{money(v)}</td>
          </tr>
        ))}
        <tr className="border-t font-semibold">
          <td className="pt-2">Net settlement</td>
          <td className="text-right pt-2">{money(data.total_settlement_amount)}</td>
        </tr>
      </tbody>
    </table>
  );
}
