import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { DateInput } from "../../../shared/components/DateInput";
import { decideProbation, getProbationHistory, type ProbationDecision, type ProbationOutcome } from "../api";

/** Probation history (package 1.10): every confirm / extend / end decision, newest first. */

const OUTCOME: Record<string, string> = {
  confirmed: "Confirmed",
  extended: "Extended",
  not_confirmed: "Not confirmed",
};

/** Today as YYYY-MM-DD in the browser's own calendar, for comparing with a date-only value. */
function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function ProbationHistoryCard({
  employeeId,
  probationEndDate,
  probationStatus,
  canDecide = false,
  onDecided,
}: {
  employeeId: string;
  probationEndDate: string | null | undefined;
  probationStatus: string | null | undefined;
  /** HR (hr.employees, operate, company): confirm, extend or end the probation (package 25 phase 3). */
  canDecide?: boolean;
  onDecided?: () => void;
}) {
  const [rows, setRows] = useState<ProbationDecision[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<ProbationOutcome>("confirmed");
  const [newEnd, setNewEnd] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    getProbationHistory(employeeId)
      .then(setRows)
      .catch((err) => setError(parseApiError(err).message));
  }, [employeeId]);

  const decided = probationStatus === "confirmed" || probationStatus === "not_confirmed";
  const ended = Boolean(probationEndDate) && (probationEndDate as string) <= todayIso();

  async function decide(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (outcome === "extended" && (!newEnd || !reason.trim())) {
      setFormError("To extend, give the new end date and a reason.");
      return;
    }
    setBusy(true);
    try {
      const row = await decideProbation(employeeId, {
        outcome,
        ...(outcome === "extended" ? { new_end_date: newEnd } : {}),
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      });
      setRows((current) => [row, ...(current ?? [])]);
      setReason("");
      setNewEnd("");
      onDecided?.();
    } catch (err) {
      setFormError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card stack" style={{ padding: "1.5rem" }}>
      <h3>Probation</h3>
      <p>
        Status: <strong>{probationStatus ?? "—"}</strong>
        {probationEndDate && <> · ends {new Date(probationEndDate).toLocaleDateString()}</>}
      </p>
      {error && <div className="alert alert-error">{error}</div>}
      {canDecide && probationEndDate && !decided && !ended && (
        <p className="text-sm text-muted">
          You can record the decision once the probation ends on{" "}
          {new Date(probationEndDate).toLocaleDateString()}.
        </p>
      )}
      {canDecide && probationEndDate && !decided && ended && (
        <form className="stack" onSubmit={(e) => void decide(e)} aria-label="Probation decision">
          {formError && (
            <div className="alert alert-error" role="alert">
              {formError}
            </div>
          )}
          <div className="field">
            <label htmlFor="probation-outcome">Decision</label>
            <select
              id="probation-outcome"
              value={outcome}
              onChange={(e) => setOutcome(e.target.value as ProbationOutcome)}
            >
              <option value="confirmed">Confirm</option>
              <option value="extended">Extend</option>
              <option value="not_confirmed">Do not confirm</option>
            </select>
          </div>
          {outcome === "extended" && (
            <div className="field">
              <label htmlFor="probation-new-end">New end date</label>
              <DateInput id="probation-new-end" value={newEnd} onChange={(e) => setNewEnd(e.target.value)} />
            </div>
          )}
          <div className="field">
            <label htmlFor="probation-reason">Reason{outcome === "extended" ? "" : " (optional)"}</label>
            <textarea id="probation-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
          </div>
          <div className="row-end">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Record decision"}
            </button>
          </div>
        </form>
      )}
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
