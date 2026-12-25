import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, DataTable, PageHeader, PageShell, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { parseApiError } from "../../../shared/api/errors";
import { fetchMyReviews, type QueueRow } from "../api/cycleRun";
import { StatusPill } from "../components/cycleRun/FormBits";
import { RaterPicker } from "../components/cycleRun/RaterPicker";

const KIND: Record<string, string> = {
  self: "My self appraisal",
  multi_rater: "Feedback (multi-rater)",
  manager: "Manager review",
};

export const formPath = (r: Pick<QueueRow, "cycle_id" | "form_type" | "employee_id" | "level_order">) =>
  `/performance/form/${r.cycle_id}/${r.form_type}/${r.employee_id}?level=${r.level_order}`;

/** Screen 32 — every review this person owes, with its deadline (D1): their own
 * self-appraisal, each named employee they were picked to rate, each employee they
 * review. Nothing else is reachable from here. */
export function MyReviewsPage() {
  const [rows, setRows] = useState<QueueRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState("all");
  const [q, setQ] = useState("");
  const [picker, setPicker] = useState<QueueRow | null>(null);

  useEffect(() => {
    fetchMyReviews().then(setRows, (err) => setError(parseApiError(err).message));
  }, []);

  const shown = useMemo(
    () =>
      (rows ?? []).filter(
        (r) =>
          (kind === "all" || r.form_type === kind) &&
          (q.trim() === "" || r.employee_name.toLowerCase().includes(q.trim().toLowerCase())),
      ),
    [rows, kind, q],
  );

  const columns: DataTableColumn<QueueRow>[] = [
    { key: "who", header: "Employee", render: (r) => r.employee_name },
    { key: "kind", header: "Review", render: (r) => `${KIND[r.form_type]}${r.form_type === "manager" ? ` · level ${r.level_order}` : ""}` },
    { key: "cycle", header: "Cycle", render: (r) => r.cycle_name },
    { key: "deadline", header: "Deadline", render: (r) => r.deadline ?? "Process period" },
    {
      key: "status",
      header: "Status",
      render: (r) => (r.locked ? <span className="text-caption text-warning">Locked</span> : <StatusPill status={r.status} />),
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) => (
        <div className="flex justify-end gap-3">
          {r.can_choose_raters && (
            <Button size="sm" variant="ghost" onClick={() => setPicker(r)}>
              Choose raters
            </Button>
          )}
          <Link to={formPath(r)} className="text-body text-accent">
            {r.form_type === "multi_rater" ? "Share feedback" : r.status === "submitted" ? "View" : "Open"}
          </Link>
        </div>
      ),
    },
  ];
  const list = useListView({
    entity: "reviews",
    columns,
    rows: shown,
    rowKey: (r: QueueRow) => `${r.cycle_id}-${r.form_type}-${r.employee_id}-${r.level_order}`,
  });

  return (
    <PageShell>
      <PageHeader title="Reviews I owe" description="Each review is separate work with its own deadline." />
      {error && (
        <p role="alert" className="m-0 mb-4 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      <Card>
        <ListHeader list={list} />
        <div className="flex flex-wrap gap-3">
          <label className="flex flex-col gap-1 text-caption text-text-secondary">
            Kind
            <Select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
              <option value="all">All</option>
              <option value="self">My self appraisal</option>
              <option value="multi_rater">Feedback (multi-rater)</option>
              <option value="manager">Manager review</option>
            </Select>
          </label>
          <label className="flex flex-col gap-1 text-caption text-text-secondary">
            Search
            <input
              aria-label="Search by name"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
          </label>
        </div>
        {rows === null && !error ? (
          <p className="m-0 text-body text-text-secondary">Loading your reviews…</p>
        ) : (
          <DataTable
            rows={list.rows}
            rowKey={(r: QueueRow) => `${r.cycle_id}-${r.form_type}-${r.employee_id}-${r.level_order}`}
            emptyTitle="Nothing to write"
            emptyDescription="You owe no reviews right now."
            columns={list.columns}
            layout={list.layout}
            onResize={list.setWidth}
          />
        )}
      </Card>
      {picker && (
        <RaterPicker
          open
          onClose={() => setPicker(null)}
          cycleId={picker.cycle_id}
          employeeId={picker.employee_id}
          employeeName="you"
        />
      )}
    </PageShell>
  );
}
