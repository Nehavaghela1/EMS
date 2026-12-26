import { useEffect, useState } from "react";
import { useAuth } from "../../../app/auth-context";
import { parseApiError } from "../../../shared/api/errors";
import { DateInput } from "../../../shared/components/DateInput";
import { formatDate, todayIso } from "../../../shared/utils/date";
import {
  DELEGATION_KINDS,
  createDelegation,
  endDelegation,
  globalSearch,
  listMyDelegations,
  type Delegation,
  type SearchResultItem,
} from "../api";

const STATE_LABEL: Record<Delegation["state"], string> = {
  upcoming: "Starts later",
  active: "Active",
  ended: "Ended",
};

const INPUT = "border border-slate-300 rounded-md px-2 py-1 text-sm";

/**
 * "While I'm away" (SETTINGS_SPEC S41, package 25 phase 3 finding 25): hand my approvals
 * to a colleague for a date range, see what I handed over and what was handed to me, and
 * end my own hand-over early. Anyone with the Approvals inbox may use it; the server
 * decides who may act and audits every decision a colleague takes for me with both names.
 */
export function DelegationsCard() {
  const { user } = useAuth();
  const myId = user?.employee?.id ?? null;
  const [rows, setRows] = useState<Delegation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [term, setTerm] = useState("");
  const [hits, setHits] = useState<SearchResultItem[]>([]);
  const [delegate, setDelegate] = useState<SearchResultItem | null>(null);
  const [kind, setKind] = useState("all");
  const [start, setStart] = useState(todayIso());
  const [end, setEnd] = useState(todayIso());
  const [busy, setBusy] = useState(false);

  async function reload() {
    setRows(await listMyDelegations());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  useEffect(() => {
    const q = term.trim();
    if (q.length < 2 || delegate) {
      setHits([]);
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      globalSearch(q)
        .then((r) => live && setHits(r.results.filter((h) => h.type === "employee" && h.id !== myId)))
        .catch(() => live && setHits([]));
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [term, delegate, myId]);

  async function save() {
    if (!delegate) {
      setError("Choose who will approve for you.");
      return;
    }
    if (end < start) {
      setError("The last day must be on or after the first day.");
      return;
    }
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await createDelegation({ delegate_id: delegate.id, approval_type: kind, start_date: start, end_date: end });
      setStatus(`Your approvals go to ${delegate.title} from ${formatDate(start)} to ${formatDate(end)}.`);
      setDelegate(null);
      setTerm("");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function stop(row: Delegation) {
    setError(null);
    try {
      await endDelegation(row.id);
      setStatus("Hand-over ended.");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <section aria-labelledby="delegations-title" className="mt-8 border border-slate-200 rounded-lg p-4">
      <h2 id="delegations-title" className="text-base font-semibold text-slate-900">
        While you're away
      </h2>
      <p className="text-sm text-slate-500 mt-1 mb-3">
        Hand your approvals to a colleague for some days. You can still decide them yourself.
      </p>
      {error && (
        <p role="alert" className="mb-3 text-sm text-red-700">
          {error}
        </p>
      )}
      {status && (
        <p role="status" className="mb-3 text-sm text-slate-700">
          {status}
        </p>
      )}

      <div className="flex flex-wrap gap-3 items-end text-sm">
        <label className="flex flex-col">
          Hand over to
          {delegate ? (
            <span className="flex items-center gap-2 mt-1">
              <strong>{delegate.title}</strong>
              <button type="button" className="underline text-xs" onClick={() => setDelegate(null)}>
                Change
              </button>
            </span>
          ) : (
            <input
              className={`${INPUT} mt-1`}
              value={term}
              placeholder="Type a name"
              onChange={(e) => setTerm(e.target.value)}
            />
          )}
        </label>
        <label className="flex flex-col">
          Which approvals
          <select className={`${INPUT} mt-1`} value={kind} onChange={(e) => setKind(e.target.value)}>
            {DELEGATION_KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col">
          First day
          <DateInput className={`${INPUT} mt-1`} value={start} min={todayIso()} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="flex flex-col">
          Last day
          <DateInput className={`${INPUT} mt-1`} value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
        </label>
        <button
          type="button"
          disabled={busy}
          onClick={() => void save()}
          className="px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
        >
          Hand over
        </button>
      </div>
      {hits.length > 0 && !delegate && (
        <ul aria-label="People found" className="mt-2 border border-slate-200 rounded-md max-w-sm">
          {hits.map((h) => (
            <li key={h.id}>
              <button
                type="button"
                className="w-full text-left px-3 py-1.5 hover:bg-slate-50 text-sm"
                onClick={() => setDelegate(h)}
              >
                {h.title}
                {h.subtitle && <span className="text-slate-400"> · {h.subtitle}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}

      {rows !== null && rows.length === 0 && (
        <p className="mt-4 text-sm text-slate-500">You have not handed over any approvals, and nobody has handed theirs to you.</p>
      )}
      {rows !== null && rows.length > 0 && (
        <table className="mt-4 w-full text-sm" aria-label="Hand-overs">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1">Approvals</th>
              <th>From</th>
              <th>To</th>
              <th>Dates</th>
              <th>State</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} className="border-t border-slate-100">
                <td className="py-1">{r.approval_label}</td>
                <td>{r.delegator_id === myId ? "You" : r.delegator_name}</td>
                <td>{r.delegate_id === myId ? "You" : r.delegate_name}</td>
                <td>
                  {formatDate(r.start_date)} – {formatDate(r.end_date)}
                </td>
                <td>{STATE_LABEL[r.state]}</td>
                <td className="text-right">
                  {r.delegator_id === myId && r.state !== "ended" && (
                    <button type="button" className="underline text-xs" onClick={() => void stop(r)}>
                      End now
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
