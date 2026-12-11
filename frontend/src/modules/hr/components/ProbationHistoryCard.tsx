import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { getProbationHistory, type ProbationDecision } from "../api";

/** Probation history (package 1.10): every confirm / extend / end decision, newest first. */

const OUTCOME: Record<string, string> = {
  confirmed: "Confirmed",
  extended: "Extended",
  not_confirmed: "Not confirmed",
};

export function ProbationHistoryCard({
  employeeId,
  probationEndDate,
  probationStatus,
}: {
  employeeId: string;
  probationEndDate: string | null | undefined;
  probationStatus: string | null | undefined;
}) {
  const [rows, setRows] = useState<ProbationDecision[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProbationHistory(employeeId)
      .then(setRows)
      .catch((err) => setError(parseApiError(err).message));
  }, [employeeId]);

  return (
    <div className="card stack" style={{ padding: "1.5rem" }}>
      <h3>Probation</h3>
      <p>
        Status: <strong>{probationStatus ?? "—"}</strong>
        {probationEndDate && <> · ends {new Date(probationEndDate).toLocaleDateString()}</>}
      </p>
      {error && <div className="alert alert-error">{error}</div>}
      {rows && rows.length === 0 && <p>No decisions yet.</p>}
      {rows && rows.length > 0 && (
        <table className="table" aria-label="Probation decisions">
          <thead>
            <tr>
              <th>Decided</th>
              <th>Outcome</th>
              <th>End date</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.decided_at).toLocaleDateString()}</td>
                <td>{OUTCOME[r.outcome] ?? r.outcome}</td>
                <td>
                  {new Date(r.previous_end_date).toLocaleDateString()}
                  {r.new_end_date && ` → ${new Date(r.new_end_date).toLocaleDateString()}`}
                </td>
                <td>{r.reason ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
