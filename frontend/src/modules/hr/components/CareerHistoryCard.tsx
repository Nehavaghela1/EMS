import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { getCareerHistory, type CareerEvent } from "../api";

/**
 * Career history (phase 6, package 6.5): every change of position, level, department
 * and work location, newest first. Department and location names are as they were then.
 */

const FIELD_LABELS: Record<CareerEvent["field"], string> = {
  position: "Position",
  level: "Level",
  department: "Department",
  location: "Location",
};

export function CareerHistoryCard({ employeeId }: { employeeId: string }) {
  const [rows, setRows] = useState<CareerEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getCareerHistory(employeeId)
      .then(setRows)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, [employeeId]);

  return (
    <section
      aria-labelledby="career-history"
      className="card"
      style={{ padding: "1.5rem", borderRadius: "10px", background: "#ffffff", border: "1px solid #e2e8f0" }}
    >
      <h3 id="career-history" style={{ margin: "0 0 0.75rem", fontSize: "1rem", fontWeight: 700, color: "#0f172a" }}>
        Career history
      </h3>
      {error && <p role="alert" style={{ color: "#b91c1c", fontSize: "0.85rem" }}>{error}</p>}
      {rows === null ? (
        !error && <p style={{ color: "#94a3b8", fontSize: "0.85rem" }}>Loading…</p>
      ) : rows.length === 0 ? (
        <p style={{ color: "#64748b", fontSize: "0.85rem" }}>No changes recorded yet.</p>
      ) : (
        <table style={{ width: "100%", fontSize: "0.85rem", borderCollapse: "collapse" }}>
          <thead>
            <tr style={{ textAlign: "left", color: "#64748b" }}>
              <th style={{ padding: "4px 8px 4px 0" }}>Date</th>
              <th style={{ padding: "4px 8px 4px 0" }}>Change</th>
              <th style={{ padding: "4px 8px 4px 0" }}>From</th>
              <th style={{ padding: "4px 8px 4px 0" }}>To</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={`${r.recorded_at}-${r.field}-${i}`} style={{ borderTop: "1px solid #e2e8f0" }}>
                <td style={{ padding: "6px 8px 6px 0" }}>{r.effective_date}</td>
                <td style={{ padding: "6px 8px 6px 0" }}>{FIELD_LABELS[r.field]}</td>
                <td style={{ padding: "6px 8px 6px 0", color: "#64748b" }}>{r.old_value ?? "—"}</td>
                <td style={{ padding: "6px 8px 6px 0" }}>{r.new_value ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
