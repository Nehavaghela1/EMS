import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { parseApiError } from "../../../shared/api/errors";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { listResignations, type Employee } from "../api";

/**
 * Resignation queue (package 25 phase 3, finding 23). A manager sees their own team's
 * resignations, HR the whole company (the server decides the reach). Waiting ones show
 * first; "Show decided" adds the approved and rejected. A row opens the person's
 * Resignation & FnF tab, where the decision is taken: one place to decide.
 */
const STATUS_LABEL: Record<string, string> = {
  submitted: "Waiting for a decision",
  approved: "Approved",
  rejected: "Rejected",
};

const day = (v: string | null | undefined) => (v ? new Date(v).toLocaleDateString() : "—");

const COLUMNS: DataTableColumn<Employee>[] = [
  {
    key: "name",
    header: "Employee",
    render: (e) => (
      <>
        <Link to={`/employees/${e.id}?tab=exit`}>
          {e.first_name} {e.last_name ?? ""}
        </Link>{" "}
        <span className="text-sm">{e.employee_code}</span>
      </>
    ),
  },
  {
    key: "status",
    header: "Status",
    render: (e) => STATUS_LABEL[e.resignation_status ?? ""] ?? e.resignation_status ?? "—",
  },
  { key: "resignation_date", header: "Resigned on", render: (e) => day(e.resignation_date) },
  { key: "last_working_date", header: "Last working day", render: (e) => day(e.last_working_date) },
];

export function ResignationQueuePage() {
  const [items, setItems] = useState<Employee[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDecided, setShowDecided] = useState(false);

  useEffect(() => {
    listResignations()
      .then(setItems)
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  const shown = useMemo(
    () => (items ?? []).filter((e) => showDecided || e.resignation_status === "submitted"),
    [items, showDecided],
  );

  const list = useListView({
    entity: "resignations",
    columns: COLUMNS,
    rows: items ? shown : undefined,
    rowKey: (e: Employee) => e.id,
  });

  return (
    <div className="stack">
      <div className="row-between">
        <h1>Resignations</h1>
        <label className="row">
          <input type="checkbox" checked={showDecided} onChange={(e) => setShowDecided(e.target.checked)} />
          Show decided
        </label>
      </div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {items === null && !error && <p className="text-muted">Loading…</p>}
      {items && shown.length === 0 && (
        <p className="text-muted">
          {showDecided
            ? "No resignations yet."
            : "No resignation is waiting for a decision. Tick Show decided to see past ones."}
        </p>
      )}
      {items && shown.length > 0 && (
        <section className="card" aria-label="Resignations">
          <ListHeader list={list} />
          <DataTable
            columns={list.columns}
            rows={list.rows}
            rowKey={(e) => e.id}
            layout={list.layout}
            onResize={list.setWidth}
            emptyTitle="No one in this view"
          />
        </section>
      )}
    </div>
  );
}
