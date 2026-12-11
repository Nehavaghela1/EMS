import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { listClearanceQueue, type ClearanceQueueItem } from "../api";

/**
 * Clearance queue (package 1.10, closes the 2.6 gap): people leaving who still need a
 * sign-off. HR sees everyone; a department head with a clearance function (IT, HR,
 * finance) sees the ones waiting for their department. Open a person to tick items.
 */
function Tick({ done }: { done: boolean }) {
  return <span aria-label={done ? "Done" : "Waiting"}>{done ? "✓" : "…"}</span>;
}

export function ClearanceQueuePage() {
  const [items, setItems] = useState<ClearanceQueueItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listClearanceQueue()
      .then((page) => setItems(page.items))
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  return (
    <div className="stack">
      <PageHeader title="Exit clearance queue" />
      {error && <div className="alert alert-error">{error}</div>}
      {items && items.length === 0 && <p>No one is waiting for clearance.</p>}
      {items && items.length > 0 && (
        <div className="card">
          <table className="table" aria-label="Clearance queue">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Department</th>
                <th>Last working day</th>
                <th>IT</th>
                <th>HR</th>
                <th>Finance</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id}>
                  <td>
                    <Link to={`/employees/${i.id}`}>{i.name}</Link> <span className="text-sm">{i.employee_code}</span>
                  </td>
                  <td>{i.department_name ?? "—"}</td>
                  <td>{i.last_working_date ? new Date(i.last_working_date).toLocaleDateString() : "—"}</td>
                  <td><Tick done={i.it_clearance} /></td>
                  <td><Tick done={i.hr_clearance} /></td>
                  <td><Tick done={i.finance_clearance} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
