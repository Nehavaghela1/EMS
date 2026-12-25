import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  cancelLetter,
  downloadLetter,
  listLetterTypes,
  listMyLetters,
  requestLetter,
  type Letter,
  type LetterType,
  type LetterTypeInfo,
} from "../api";
import { useCanEdit } from "../../../app/useCanEdit";
import { DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

/**
 * My letters (phase 6, package 6.4). An employee asks HR for a bonafide certificate or
 * an address proof letter, follows the request, and downloads the letter once issued.
 * Experience and relieving letters are issued by HR after the last working day.
 */

export const LETTER_STATUS: Record<Letter["status"], string> = {
  pending: "Waiting for HR",
  issued: "Issued",
  rejected: "Rejected",
  cancelled: "Cancelled",
};

export function MyLettersPage() {
  const [types, setTypes] = useState<LetterTypeInfo[]>([]);
  const [letters, setLetters] = useState<Letter[] | null>(null);
  const [letterType, setLetterType] = useState<LetterType | "">("");
  const [purpose, setPurpose] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { canOperate } = useCanEdit("hr.letters");

  async function reload() {
    setLetters(await listMyLetters());
  }

  useEffect(() => {
    listLetterTypes()
      .then(setTypes)
      .catch((err: unknown) => setError(parseApiError(err).message));
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  const requestable = types.filter((t) => !t.for_former_employees);
  const chosen = types.find((t) => t.key === letterType);
  const labelOf = (key: LetterType) => types.find((t) => t.key === key)?.label ?? key;

  async function send() {
    if (!letterType) return;
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await requestLetter(letterType, purpose.trim() || null);
      setLetterType("");
      setPurpose("");
      setStatus("Letter requested. HR will issue it.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function act(fn: () => Promise<unknown>, done?: string) {
    setError(null);
    try {
      await fn();
      if (done) setStatus(done);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<Letter>[] = [
    { key: "letter_type", header: "Letter", render: (l) => <span className="font-medium">{labelOf(l.letter_type)}</span> },
    { key: "status", header: "Status", render: (l) => LETTER_STATUS[l.status] },
    {
      key: "details",
      header: "Details",
      render: (l) => [l.purpose, l.rejection_reason].filter(Boolean).join(" · ") || "—",
    },
    {
      key: "actions",
      header: "",
      render: (l) => (
        <>
          {l.status === "issued" && (
            <button
              type="button"
              onClick={() => act(() => downloadLetter(l.id))}
              className="text-sm text-indigo-700 hover:underline"
            >
              Download {labelOf(l.letter_type)}
            </button>
          )}
          {l.status === "pending" && canOperate && (
            <button
              type="button"
              onClick={() => act(() => cancelLetter(l.id), "Request cancelled.")}
              className="text-sm text-slate-600 hover:underline"
            >
              Cancel
            </button>
          )}
        </>
      ),
    },
  ];
  const list = useListView({ entity: "letters", columns, rows: letters ?? undefined, rowKey: (l: Letter) => l.id });

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-3xl">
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

        {canOperate && (
        <section aria-labelledby="letters-request" className="mb-8">
          <h2 id="letters-request" className="text-base font-semibold text-slate-900">
            Ask for a letter
          </h2>
          <p className="text-sm text-slate-500 mb-3">
            Experience and relieving letters are issued by HR after your last working day.
          </p>
          <label htmlFor="letter-type" className="block text-sm text-slate-800 mb-1">
            Letter
          </label>
          <select
            id="letter-type"
            value={letterType}
            onChange={(e) => setLetterType(e.target.value as LetterType | "")}
            className="mb-3 w-full max-w-sm border border-slate-300 rounded-md px-3 py-2 text-sm"
          >
            <option value="">Choose a letter</option>
            {requestable.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
          {chosen?.needs_purpose && (
            <>
              <label htmlFor="letter-purpose" className="block text-sm text-slate-800 mb-1">
                What is it for?
              </label>
              <input
                id="letter-purpose"
                value={purpose}
                maxLength={300}
                onChange={(e) => setPurpose(e.target.value)}
                placeholder="For example: opening a bank account"
                className="mb-3 w-full max-w-sm border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
            </>
          )}
          <div>
            <button
              type="button"
              onClick={send}
              disabled={busy || !letterType || (chosen?.needs_purpose === true && !purpose.trim())}
              className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
            >
              {busy ? "Sending…" : "Ask HR"}
            </button>
          </div>
        </section>
        )}

        <section aria-labelledby="letters-mine">
          <h2 id="letters-mine" className="text-base font-semibold text-slate-900 mb-2">
            Your letters
          </h2>
          {letters === null ? (
            !error && <p className="text-slate-400">Loading…</p>
          ) : letters.length === 0 ? (
            <p className="text-sm text-slate-600">No letters yet.</p>
          ) : (
            <>
              <ListHeader list={list} />
              <DataTable
                columns={list.columns}
                rows={list.rows}
                rowKey={(l) => l.id}
                layout={list.layout}
                onResize={list.setWidth}
                emptyTitle="No letters in this view"
              />
            </>
          )}
        </section>
      </div>
    </div>
  );
}
