import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { parseApiError } from "../../../shared/api/errors";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { loadEveryPage, useListView } from "../../../shared/components/useListView";
import { listClearanceQueue, type ClearanceQueueItem } from "../api";

/**
 * Clearance queue (package 1.10, closes the 2.6 gap): people leaving who still need a
 * sign-off. HR sees everyone; a department head with a clearance function (IT, HR,
 * finance) sees the ones waiting for their department. Open a person to tick items.
 */
function Tick({ done }: { done: boolean }) {
  return <span aria-label={done ? "Done" : "Waiting"}>{done ? "✓" : "…"}</span>;
}

const COLUMNS: DataTableColumn<ClearanceQueueItem>[] = [
  {
    key: "name",
    header: "Employee",
    render: (i) => (
      <>
        <Link to={`/employees/${i.id}`}>{i.name}</Link> <span className="text-sm">{i.employee_code}</span>
      </>
    ),
  },
  { key: "department", header: "Department", render: (i) => i.department_name ?? "—" },
  {
    key: "last_working_date",
    header: "Last working day",
    render: (i) => (i.last_working_date ? new Date(i.last_working_date).toLocaleDateString() : "—"),
  },
  { key: "it", header: "IT", render: (i) => <Tick done={i.it_clearance} /> },
  { key: "hr", header: "HR", render: (i) => <Tick done={i.hr_clearance} /> },
  { key: "finance", header: "Finance", render: (i) => <Tick done={i.finance_clearance} /> },
];

export function ClearanceQueuePage() {
  const [items, setItems] = useState<ClearanceQueueItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listClearanceQueue()
      .then((page) => setItems(page.items))
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  const list = useListView({
    entity: "clearance_queue",
    columns: COLUMNS,
    rows: items ?? undefined,
    rowKey: (i: ClearanceQueueItem) => i.id,
    loadAllRows: () => loadEveryPage((p) => listClearanceQueue(p)),
  });

  return (
    <div className="stack">
      {error && <div className="alert alert-error">{error}</div>}
      {items && items.length === 0 && <p>No one is waiting for clearance.</p>}
      {items && items.length > 0 && (
        <section className="card" aria-label="Clearance queue">
          <ListHeader list={list} />
          <DataTable
            columns={list.columns}
            rows={list.rows}
            rowKey={(i) => i.id}
            layout={list.layout}
            onResize={list.setWidth}
            emptyTitle="No one in this view"
          />
        </section>
      )}
    </div>
  );
}
