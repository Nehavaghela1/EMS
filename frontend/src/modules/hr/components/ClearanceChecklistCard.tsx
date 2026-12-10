import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { getEmployeeChecklist, tickChecklistItem, type EmployeeChecklistItem } from "../api";

/**
 * Exit clearance checklist for one leaving employee (phase 6, offboarding). Shows the
 * items of the clearances the viewer may sign off; every item of a clearance must be
 * ticked before that clearance can be signed off. Hidden when there is nothing to show.
 */

const FUNCTION_LABELS: Record<EmployeeChecklistItem["function"], string> = {
  it: "IT",
  finance: "Finance",
  hr: "HR",
};

export function ClearanceChecklistCard({ employeeId }: { employeeId: string }) {
  const [rows, setRows] = useState<EmployeeChecklistItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getEmployeeChecklist(employeeId)
      .then(setRows)
      .catch(() => setRows([]));
  }, [employeeId]);

  async function toggle(row: EmployeeChecklistItem) {
    setError(null);
    try {
      setRows(await tickChecklistItem(employeeId, row.item_id, !row.ticked));
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="clearance-checklist" className="mt-3">
      <h5 id="clearance-checklist" style={{ fontSize: "0.85rem", margin: "0 0 0.5rem" }}>
        Clearance checklist
      </h5>
      {error && (
        <p role="alert" style={{ color: "#b91c1c", fontSize: "0.8rem" }}>
          {error}
        </p>
      )}
      <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {rows.map((r) => (
          <li key={r.item_id} style={{ fontSize: "0.85rem", marginBottom: "4px" }}>
            <label style={{ display: "flex", gap: "6px", alignItems: "center" }}>
              <input type="checkbox" checked={r.ticked} onChange={() => toggle(r)} />
              <span>
                {FUNCTION_LABELS[r.function]}: {r.label}
              </span>
            </label>
          </li>
        ))}
      </ul>
    </section>
  );
}
