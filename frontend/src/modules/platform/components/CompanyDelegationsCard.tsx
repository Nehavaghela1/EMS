import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { endDelegation, listCompanyDelegations, type Delegation } from "../api";

const STATE_LABEL: Record<Delegation["state"], string> = {
  upcoming: "Starts later",
  active: "Active",
  ended: "Ended",
};

/**
 * Every approval hand-over in the company (S41, package 25 phase 3 finding 25), for whoever
 * reads the Approvals settings (platform.approvals view company). Ending one, for example
 * when the person came back early and forgot, needs configure, as on the server.
 */
export function CompanyDelegationsCard({ canEnd }: { canEnd: boolean }) {
  const [rows, setRows] = useState<Delegation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reload() {
    setRows(await listCompanyDelegations());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function stop(row: Delegation) {
    setError(null);
    try {
      await endDelegation(row.id);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <section aria-labelledby="company-delegations" className="mt-8">
      <h2 id="company-delegations" className="text-base font-semibold text-slate-900">
        Hand-overs
      </h2>
      <p className="text-sm text-slate-500 mt-1 mb-3">
        People who handed their approvals to a colleague while away. Each decision taken that way is in the audit log
        with both names.
      </p>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {rows !== null && rows.length === 0 && <p className="text-sm text-slate-500">Nobody has handed over approvals.</p>}
      {rows !== null && rows.length > 0 && (
        <table className="w-full text-sm" aria-label="Company hand-overs">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1">From</th>
              <th>To</th>
              <th>Approvals</th>
              <th>Dates</th>
              <th>State</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-slate-100">
                <td className="py-1">{r.delegator_name}</td>
                <td>{r.delegate_name}</td>
                <td>{r.approval_label}</td>
                <td>
                  {formatDate(r.start_date)} – {formatDate(r.end_date)}
                </td>
                <td>{STATE_LABEL[r.state]}</td>
                <td className="text-right">
                  {canEnd && r.state !== "ended" && (
                    <button
                      type="button"
                      className="underline text-xs"
                      aria-label={`End ${r.delegator_name}'s hand-over`}
                      onClick={() => void stop(r)}
                    >
                      End
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
