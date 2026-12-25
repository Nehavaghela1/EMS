import { useCallback, useEffect, useState } from "react";
import { Button, Card, DataTable, Select, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { BulkActionsBar, type BulkAction } from "../../../shared/components/BulkActionsBar";
import { useListView } from "../../../shared/components/useListView";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { listDepartments } from "../../hr/api";
import { listLocations } from "../../identity/api";
import {
  deliverPayslips,
  generatePayslips,
  holdBackPayslips,
  listPayslipChannels,
  listRunPayslips,
  releasePayslips,
  type PayslipChannel,
  type RunPayslipFilters,
  type RunPayslipRow,
} from "../api/runPayslips";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function YesNo({ yes }: { yes: boolean }) {
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-caption font-semibold ${
        yes ? "bg-success-bg text-success" : "bg-surface-subtle text-text-muted"
      }`}
    >
      {yes ? "Yes" : "No"}
    </span>
  );
}

/**
 * Package 9 Part C (P53): release, hold back, send and generate a finalized run's payslips.
 * One send button per delivery channel the server reports as set up, nothing for the others
 * (Rule 14). Bulk actions (the shared bulk bar) apply to the ticked rows only.
 */
export function ManagePayslips({
  runId,
  periodLabel,
  canOperate,
}: {
  runId: string;
  periodLabel: string;
  canOperate: boolean;
}) {
  const { notify } = useToast();
  const [rows, setRows] = useState<RunPayslipRow[] | null>(null);
  const [channels, setChannels] = useState<PayslipChannel[]>([]);
  const [departments, setDepartments] = useState<{ id: string; name: string }[]>([]);
  const [locations, setLocations] = useState<{ id: string; name: string }[]>([]);
  const [filters, setFilters] = useState<RunPayslipFilters>({});
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await listRunPayslips(runId, filters));
      setError(null);
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [runId, filters]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    listPayslipChannels(runId).then(setChannels, () => setChannels([]));
    listDepartments({ limit: 100 }).then(
      (p) => setDepartments(p.items.map((d) => ({ id: d.id, name: d.name }))),
      () => setDepartments([]),
    );
    listLocations().then(
      (l) => setLocations(l.map((x) => ({ id: x.id, name: x.name }))),
      () => setLocations([]),
    );
  }, [runId]);

  const columns: DataTableColumn<RunPayslipRow>[] = [
    { key: "code", header: "Employee Number", render: (r) => r.employee_code },
    {
      key: "name",
      header: "Employee Name",
      render: (r) => (
        <span>
          {r.name}
          {!r.active && <span className="ml-2 text-caption text-text-muted">(relieved)</span>}
        </span>
      ),
    },
    { key: "dept", header: "Department", render: (r) => r.department ?? "—" },
    { key: "loc", header: "Location", render: (r) => r.location ?? "—" },
    { key: "month", header: "Month", render: (r) => `${MONTHS[r.month - 1]} ${r.year}` },
    { key: "rel", header: "Payslip Released", render: (r) => <YesNo yes={r.released} /> },
    { key: "mail", header: "Email Sent", render: (r) => <YesNo yes={r.email_sent} /> },
  ];
  const list = useListView({ entity: "payslips", columns, rows: rows ?? undefined, rowKey: (r: RunPayslipRow) => r.employee_id });

  /** A bulk action on the ticked rows: say what the server did, then reload. A refusal
   * is shown by the bulk bar. */
  const bulk =
    (action: (ids: string[]) => Promise<string>) =>
    async (picked: RunPayslipRow[]) => {
      notify(await action(picked.map((r) => r.employee_id)), "success");
      await load();
    };
  const bulkActions: BulkAction<RunPayslipRow>[] = [
    {
      id: "release",
      label: "Release Payslips",
      run: bulk(async (ids) => `${(await releasePayslips(runId, ids)).updated} payslips released.`),
    },
    {
      id: "hold",
      label: "Hold Back Payslips",
      run: bulk(async (ids) => `${(await holdBackPayslips(runId, ids)).updated} payslips held back.`),
    },
    ...channels.map((c) => ({
      id: `send-${c.key}`,
      label: c.label,
      run: bulk(async (ids) => {
        const r = await deliverPayslips(runId, c.key, ids);
        const skipped = r.skipped.length ? ` ${r.skipped.length} not sent: ${r.skipped[0].reason}.` : "";
        return `${r.sent} payslips sent.${skipped}`;
      }),
    })),
    {
      id: "generate",
      label: "Generate",
      run: bulk(async (ids) => {
        await generatePayslips(runId, ids);
        return "Payslips generated.";
      }),
    },
  ];

  return (
    <Card
      title={`Payslips — ${periodLabel}`}
      description="Here you can release payslips for employees and download the payslips."
    >
      <p className="m-0 rounded-control bg-warning-bg px-3 py-2 text-caption text-warning">
        Payslips can only be sent to active employees. Employees who are relieved will not receive
        Payslips.
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-caption text-text-muted">
          Department
          <Select
            aria-label="Department"
            value={filters.department_id ?? ""}
            onChange={(e) => setFilters((f) => ({ ...f, department_id: e.target.value || undefined }))}
          >
            <option value="">All departments</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-caption text-text-muted">
          Location
          <Select
            aria-label="Location"
            value={filters.location_id ?? ""}
            onChange={(e) => setFilters((f) => ({ ...f, location_id: e.target.value || undefined }))}
          >
            <option value="">All locations</option>
            {locations.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </Select>
        </label>
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setFilters((f) => ({ ...f, search: search.trim() || undefined }));
          }}
        >
          <label className="flex flex-col gap-1 text-caption text-text-muted">
            Search
            <input
              aria-label="Search payslips"
              value={search}
              maxLength={100}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Name or employee number"
              className="rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
          </label>
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </div>

      <ListHeader list={list} />
      {canOperate && <BulkActionsBar list={list} noun={{ one: "payslip", many: "payslips" }} actions={bulkActions} />}

      {error ? (
        <p role="alert" className="m-0 text-body text-danger">
          {error}
        </p>
      ) : rows === null ? (
        <p className="m-0 text-caption text-text-muted">Loading payslips…</p>
      ) : (
        <DataTable<RunPayslipRow>
          columns={list.columns}
          rows={list.rows}
          rowKey={(r) => r.employee_id}
          emptyTitle="No payslips match"
          layout={list.layout}
          onResize={list.setWidth}
          {...(canOperate ? { selection: list.selection, selectLabel: (r: RunPayslipRow) => `Select ${r.name}` } : {})}
        />
      )}
    </Card>
  );
}

export default ManagePayslips;
