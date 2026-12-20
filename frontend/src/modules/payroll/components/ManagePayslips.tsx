import { useCallback, useEffect, useState } from "react";
import { Button, Card, DataTable, Select } from "../../../shared/ui";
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
 * (Rule 14). Bulk actions apply to the ticked rows only.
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
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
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

  const all = rows ?? [];
  const allPicked = all.length > 0 && all.every((r) => picked.includes(r.employee_id));
  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const run = async (action: () => Promise<string>) => {
    setBusy(true);
    try {
      notify(await action(), "success");
      setPicked([]);
      await load();
    } catch (err) {
      notify(parseApiError(err).message, "error");
    } finally {
      setBusy(false);
    }
  };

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

      {canOperate && (
        <div className="flex flex-wrap items-center gap-2" aria-label="Bulk actions">
          <span className="text-caption text-text-muted">{picked.length} selected</span>
          <Button
            disabled={busy || picked.length === 0}
            onClick={() =>
              void run(async () => {
                const r = await releasePayslips(runId, picked);
                return `${r.updated} payslips released.`;
              })
            }
          >
            Release Payslips
          </Button>
          <Button
            variant="secondary"
            disabled={busy || picked.length === 0}
            onClick={() =>
              void run(async () => {
                const r = await holdBackPayslips(runId, picked);
                return `${r.updated} payslips held back.`;
              })
            }
          >
            Hold Back Payslips
          </Button>
          {channels.map((c) => (
            <Button
              key={c.key}
              variant="secondary"
              disabled={busy || picked.length === 0}
              onClick={() =>
                void run(async () => {
                  const r = await deliverPayslips(runId, c.key, picked);
                  const skipped = r.skipped.length ? ` ${r.skipped.length} not sent: ${r.skipped[0].reason}.` : "";
                  return `${r.sent} payslips sent.${skipped}`;
                })
              }
            >
              {c.label}
            </Button>
          ))}
          <Button
            variant="secondary"
            disabled={busy || picked.length === 0}
            onClick={() =>
              void run(async () => {
                await generatePayslips(runId, picked);
                return "Payslips generated.";
              })
            }
          >
            Generate
          </Button>
        </div>
      )}

      {error ? (
        <p role="alert" className="m-0 text-body text-danger">
          {error}
        </p>
      ) : rows === null ? (
        <p className="m-0 text-caption text-text-muted">Loading payslips…</p>
      ) : (
        <DataTable
          columns={[
            ...(canOperate
              ? [
                  {
                    key: "pick",
                    header: "",
                    render: (r: RunPayslipRow) => (
                      <input
                        type="checkbox"
                        aria-label={`Select ${r.name}`}
                        checked={picked.includes(r.employee_id)}
                        onChange={() => toggle(r.employee_id)}
                      />
                    ),
                  },
                ]
              : []),
            { key: "code", header: "Employee Number", render: (r: RunPayslipRow) => r.employee_code },
            {
              key: "name",
              header: "Employee Name",
              render: (r: RunPayslipRow) => (
                <span>
                  {r.name}
                  {!r.active && <span className="ml-2 text-caption text-text-muted">(relieved)</span>}
                </span>
              ),
            },
            { key: "dept", header: "Department", render: (r: RunPayslipRow) => r.department ?? "—" },
            { key: "loc", header: "Location", render: (r: RunPayslipRow) => r.location ?? "—" },
            { key: "month", header: "Month", render: (r: RunPayslipRow) => `${MONTHS[r.month - 1]} ${r.year}` },
            { key: "rel", header: "Payslip Released", render: (r: RunPayslipRow) => <YesNo yes={r.released} /> },
            { key: "mail", header: "Email Sent", render: (r: RunPayslipRow) => <YesNo yes={r.email_sent} /> },
          ]}
          rows={all}
          rowKey={(r) => r.employee_id}
          emptyTitle="No payslips match"
        />
      )}
      {canOperate && all.length > 0 && (
        <div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setPicked(allPicked ? [] : all.map((r) => r.employee_id))}
          >
            {allPicked ? "Clear selection" : `Select all ${all.length}`}
          </Button>
        </div>
      )}
    </Card>
  );
}

export default ManagePayslips;
