import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { ListHeader } from "../../../shared/components/ListHeader";
import { loadEveryPage, useListView } from "../../../shared/components/useListView";
import {
  downloadAuditLogExport,
  fetchAuditLogs,
  getJobStatus,
  requestAuditLogExport,
  type AuditLogFilters,
  type AuditLogItem,
  type AuditLogListResponse,
} from "../api";

/**
 * Audit log (package 1.10). Who did what and when in this company, filtered by action,
 * person, record type and date. An export runs in the background; this page follows the
 * job and offers the file when it is ready (it expires after 24 hours).
 */

const EMPTY: AuditLogFilters = { action: "", actor_email: "", entity_type: "", date_from: "", date_to: "" };
const POLL_MS = 2000;

function clean(filters: AuditLogFilters): AuditLogFilters {
  const out: AuditLogFilters = {};
  for (const [k, v] of Object.entries(filters)) {
    if (typeof v === "string" && v.trim()) out[k as keyof AuditLogFilters] = v.trim();
  }
  return out;
}

type ExportState =
  | { kind: "idle" }
  | { kind: "running"; jobId: string }
  | { kind: "ready"; jobId: string; rows: number | null }
  | { kind: "failed"; message: string };

export function AuditLogPage({ pollMs = POLL_MS }: { pollMs?: number }) {
  const [form, setForm] = useState<AuditLogFilters>(EMPTY);
  const [applied, setApplied] = useState<AuditLogFilters>({});
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditLogListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exportState, setExportState] = useState<ExportState>({ kind: "idle" });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      setData(await fetchAuditLogs({ ...applied, page, limit: 25 }));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }, [applied, page]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  function apply(e: FormEvent) {
    e.preventDefault();
    setPage(1);
    setApplied(clean(form));
  }

  function reset() {
    setForm(EMPTY);
    setPage(1);
    setApplied({});
  }

  function follow(jobId: string) {
    timer.current = setTimeout(async () => {
      try {
        const job = await getJobStatus(jobId);
        if (job.status === "success") {
          const rows = typeof job.result?.row_count === "number" ? job.result.row_count : null;
          setExportState({ kind: "ready", jobId, rows });
        } else if (job.status === "failure") {
          setExportState({ kind: "failed", message: job.error || "The export failed. Try again." });
        } else {
          follow(jobId);
        }
      } catch (err) {
        setExportState({ kind: "failed", message: parseApiError(err).message });
      }
    }, pollMs);
  }

  async function startExport() {
    try {
      const { job_id } = await requestAuditLogExport(applied);
      setExportState({ kind: "running", jobId: job_id });
      follow(job_id);
    } catch (err) {
      setExportState({ kind: "failed", message: parseApiError(err).message });
    }
  }

  async function download(jobId: string) {
    try {
      await downloadAuditLogExport(jobId);
    } catch (err) {
      setExportState({ kind: "failed", message: parseApiError(err).message });
    }
  }

  const columns: DataTableColumn<AuditLogItem>[] = [
    { key: "created_at", label: "When", render: (item) => new Date(item.created_at).toLocaleString() },
    { key: "actor_email", label: "Who", render: (item) => item.actor_email ?? "System" },
    { key: "action", label: "Action", render: (item) => item.action },
    { key: "entity_type", label: "Record", render: (item) => item.entity_type ?? "" },
  ];
  const list = useListView({
    entity: "audit_log",
    columns,
    rows: data?.items,
    rowKey: (item: AuditLogItem) => item.id,
    loadAllRows: () => loadEveryPage((p, size) => fetchAuditLogs({ ...applied, page: p, limit: size })),
  });

  const field = (key: keyof AuditLogFilters, label: string, type = "text") => (
    <div className="field">
      <label htmlFor={`audit_${key}`}>{label}</label>
      <input
        id={`audit_${key}`}
        type={type}
        value={form[key] ?? ""}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <div className="stack">
      <form className="card row" style={{ gap: 12, flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={apply}>
        {field("action", "Action")}
        {field("actor_email", "Person (email)")}
        {field("entity_type", "Record type")}
        {field("date_from", "From", "date")}
        {field("date_to", "To", "date")}
        <button className="btn btn-primary" type="submit">
          Filter
        </button>
        <button className="btn" type="button" onClick={reset}>
          Clear
        </button>
      </form>

      <div className="card row" style={{ gap: 12, alignItems: "center" }}>
        {exportState.kind !== "running" && (
          <button className="btn" type="button" onClick={() => void startExport()}>
            Export to CSV
          </button>
        )}
        {exportState.kind === "running" && <span role="status">Preparing the export…</span>}
        {exportState.kind === "ready" && (
          <>
            <span role="status">
              Export ready{exportState.rows !== null ? ` (${exportState.rows} rows)` : ""}. It expires in 24 hours.
            </span>
            <button className="btn btn-primary" type="button" onClick={() => void download(exportState.jobId)}>
              Download
            </button>
          </>
        )}
        {exportState.kind === "failed" && (
          <span role="alert" className="text-error">
            {exportState.message}
          </span>
        )}
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        {/* The audit log keeps its own export: the complete compliance file (job, 100,000 rows). One export per list. */}
        <ListHeader list={list} noExport />
        <DataTable
          columns={list.columns}
          page={data ? { ...data, items: list.rows } : undefined}
          layout={list.layout}
          onResize={list.setWidth}
          isLoading={data === null && error === null}
          isError={false}
          currentPage={page}
          onPageChange={setPage}
          sort={null}
          onSortChange={() => undefined}
          emptyMessage="No entries match."
          rowKey={(item: AuditLogItem) => item.id}
        />
      </div>
    </div>
  );
}
