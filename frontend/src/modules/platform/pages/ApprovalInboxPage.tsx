import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import { decideApproval, getApprovalInbox, type ApprovalInboxItem } from "../api";
import { DelegationsCard } from "../components/DelegationsCard";

/**
 * Approvals inbox (phase 4, package 4.3): everything waiting for the caller's decision,
 * across forms. Since package 25 phase 3 that includes leave, attendance corrections,
 * timesheets and goals (their own module decides), and what colleagues handed over. Approving at one level of a multi-level flow passes the request on to
 * the next approver; the last approval applies it.
 */

export function ApprovalInboxPage() {
  const [items, setItems] = useState<ApprovalInboxItem[] | null>(null);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function reload() {
    setItems(await getApprovalInbox());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function decide(item: ApprovalInboxItem, approve: boolean) {
    setBusy(item.id);
    setError(null);
    setStatus(null);
    try {
      const result = await decideApproval(item.id, approve, comments[item.id]?.trim() || null);
      setStatus(
        result.outcome === "advanced"
          ? "Approved at your level; passed to the next approver."
          : result.outcome === "approved"
            ? "Approved."
            : "Rejected.",
      );
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(null);
    }
  }

  const columns: DataTableColumn<ApprovalInboxItem>[] = [
    {
      key: "requester",
      header: "From",
      render: (item) => (
        <>
          {item.requester_name}
          <div className="text-xs text-slate-400">{item.requester_code}</div>
        </>
      ),
    },
    {
      key: "summary",
      header: "Request",
      render: (item) => (
        <>
          {item.summary}
          <div className="text-xs text-slate-400">
            {item.form_label}
            {item.level_count > 1 ? ` · level ${item.level} of ${item.level_count}` : ""}
          </div>
          {item.on_behalf_of && <div className="text-xs text-indigo-700">On behalf of {item.on_behalf_of}</div>}
        </>
      ),
    },
    {
      key: "comment",
      header: "Comment",
      render: (item) => (
        <input
          aria-label={`Comment for ${item.requester_name}`}
          value={comments[item.id] ?? ""}
          onChange={(e) => setComments((c) => ({ ...c, [item.id]: e.target.value }))}
          maxLength={500}
          className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
        />
      ),
    },
    {
      key: "actions",
      header: "",
      render: (item) => (
        <div className="whitespace-nowrap">
          <button
            type="button"
            disabled={busy === item.id}
            onClick={() => decide(item, true)}
            className="px-3 py-1 bg-indigo-600 text-white text-sm rounded-md mr-2 disabled:opacity-50"
          >
            Approve
          </button>
          <button
            type="button"
            disabled={busy === item.id}
            onClick={() => decide(item, false)}
            className="px-3 py-1 border border-slate-300 text-sm rounded-md disabled:opacity-50"
          >
            Reject
          </button>
        </div>
      ),
    },
  ];
  const list = useListView({ entity: "approvals", columns, rows: items ?? undefined, rowKey: (item: ApprovalInboxItem) => item.id });

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {status && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            {status}
          </p>
        )}
        <p className="text-sm text-slate-500 mb-4">Requests waiting for your decision.</p>
        {items === null ? (
          !error && <p className="text-slate-400">Loading…</p>
        ) : (
          <>
            <ListHeader list={list} />
            <DataTable
              columns={list.columns}
              rows={list.rows}
              rowKey={(item: ApprovalInboxItem) => item.id}
              layout={list.layout}
              onResize={list.setWidth}
              emptyTitle="Nothing is waiting for you."
            />
          </>
        )}
        <DelegationsCard />
      </div>
    </div>
  );
}
