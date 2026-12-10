import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { decideApproval, getApprovalInbox, type ApprovalInboxItem } from "../api";

/**
 * Approvals inbox (phase 4, package 4.3): everything waiting for the caller's decision,
 * across forms. Approving at one level of a multi-level flow passes the request on to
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

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title="Approvals inbox" />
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
        ) : items.length === 0 ? (
          <p className="text-sm text-slate-600">Nothing is waiting for you.</p>
        ) : (
          <table className="w-full text-left text-sm border-t border-slate-200">
            <thead className="text-slate-500">
              <tr className="border-b border-slate-200">
                <th className="py-2 pr-4 font-medium">From</th>
                <th className="py-2 pr-4 font-medium">Request</th>
                <th className="py-2 pr-4 font-medium">Comment</th>
                <th className="py-2 pr-4 font-medium" />
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id} className="border-b border-slate-200 align-top">
                  <td className="py-2 pr-4">
                    {item.requester_name}
                    <div className="text-xs text-slate-400">{item.requester_code}</div>
                  </td>
                  <td className="py-2 pr-4">
                    {item.summary}
                    <div className="text-xs text-slate-400">
                      {item.form_label}
                      {item.level_count > 1 ? ` · level ${item.level} of ${item.level_count}` : ""}
                    </div>
                  </td>
                  <td className="py-2 pr-4">
                    <input
                      aria-label={`Comment for ${item.requester_name}`}
                      value={comments[item.id] ?? ""}
                      onChange={(e) => setComments((c) => ({ ...c, [item.id]: e.target.value }))}
                      maxLength={500}
                      className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
                    />
                  </td>
                  <td className="py-2 pr-4 whitespace-nowrap">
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
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
