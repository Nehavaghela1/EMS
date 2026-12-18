import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import {
  downloadLetter,
  issueLetter,
  issueLetterDirectly,
  listEmployees,
  listLetterRequests,
  listLetterTypes,
  rejectLetter,
  type Employee,
  type Letter,
  type LetterType,
  type LetterTypeInfo,
} from "../api";
import { LETTER_STATUS } from "./MyLettersPage";
import { useCan } from "../../../app/useCan";

/**
 * Letter requests (phase 6, package 6.4), for HR. Issue or reject what employees asked
 * for, or issue a letter directly (for example a relieving letter for someone who has
 * left). The wording comes from the company's letter templates.
 */

export function LetterRequestsPage() {
  const [types, setTypes] = useState<LetterTypeInfo[]>([]);
  const [rows, setRows] = useState<Letter[] | null>(null);
  const [filter, setFilter] = useState<Letter["status"] | "">("pending");
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [former, setFormer] = useState(false);
  const [found, setFound] = useState<Employee[]>([]);
  const [employeeId, setEmployeeId] = useState("");
  const [directType, setDirectType] = useState<LetterType | "">("");
  const [directPurpose, setDirectPurpose] = useState("");
  const canIssue = useCan("hr.letters_issue", "operate", "company");
  const canDownload = useCan("hr.letters", "view");
  const canFindEmployees = useCan("hr.employees", "view", "team");
  const canEditTemplates = useCan("platform.templates", "configure", "company");

  async function reload(which = filter) {
    setRows(await listLetterRequests(which || undefined));
  }

  useEffect(() => {
    listLetterTypes()
      .then(setTypes)
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  useEffect(() => {
    reload(filter).catch((err: unknown) => setError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  const labelOf = (key: LetterType) => types.find((t) => t.key === key)?.label ?? key;
  const directSpec = types.find((t) => t.key === directType);

  async function act(fn: () => Promise<unknown>, done: string) {
    setError(null);
    setStatus(null);
    try {
      await fn();
      setStatus(done);
      setRejecting(null);
      setReason("");
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function search() {
    setError(null);
    try {
      const page = await listEmployees({ q: query.trim() || undefined, is_active: former ? false : undefined, limit: 10 });
      setFound(page.items);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title="Letter requests" />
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
        <p className="mb-6 text-sm text-slate-500">
          The wording comes from your letter templates.{" "}
          {canEditTemplates && (
            <Link to="/settings/templates" className="text-indigo-700 hover:underline">
              Edit templates
            </Link>
          )}
        </p>

        <section aria-labelledby="lr-queue" className="mb-10">
          <div className="flex items-center justify-between mb-2">
            <h2 id="lr-queue" className="text-base font-semibold text-slate-900">
              Requests
            </h2>
            <label className="text-sm text-slate-700">
              Show{" "}
              <select
                aria-label="Show"
                value={filter}
                onChange={(e) => setFilter(e.target.value as Letter["status"] | "")}
                className="border border-slate-300 rounded-md px-2 py-1 text-sm"
              >
                <option value="pending">Waiting</option>
                <option value="issued">Issued</option>
                <option value="rejected">Rejected</option>
                <option value="">All</option>
              </select>
            </label>
          </div>
          {rows === null ? (
            !error && <p className="text-slate-400">Loading…</p>
          ) : rows.length === 0 ? (
            <p className="text-sm text-slate-600">Nothing here.</p>
          ) : (
            <ul className="divide-y divide-slate-200 border-y border-slate-200">
              {rows.map((r) => (
                <li key={r.id} className="py-3">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <p className="text-sm font-medium text-slate-900">
                        {r.employee_name}
                        {r.employee_code ? ` (${r.employee_code})` : ""} — {labelOf(r.letter_type)}
                      </p>
                      <p className="text-xs text-slate-500">
                        {LETTER_STATUS[r.status]}
                        {r.purpose ? ` · ${r.purpose}` : ""}
                        {r.rejection_reason ? ` · ${r.rejection_reason}` : ""}
                      </p>
                    </div>
                    <div className="flex gap-3">
                      {r.status === "pending" && canIssue && (
                        <>
                          <button
                            type="button"
                            onClick={() => act(() => issueLetter(r.id), "Letter issued.")}
                            className="text-sm text-indigo-700 hover:underline"
                          >
                            Issue
                          </button>
                          <button
                            type="button"
                            onClick={() => setRejecting(r.id)}
                            className="text-sm text-slate-600 hover:underline"
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {r.status === "issued" && canDownload && (
                        <button
                          type="button"
                          onClick={() => downloadLetter(r.id).catch((err: unknown) => setError(parseApiError(err).message))}
                          className="text-sm text-indigo-700 hover:underline"
                        >
                          Download
                        </button>
                      )}
                    </div>
                  </div>
                  {rejecting === r.id && canIssue && (
                    <div className="mt-2 flex gap-2 items-center">
                      <label htmlFor={`reason-${r.id}`} className="text-sm text-slate-700">
                        Reason
                      </label>
                      <input
                        id={`reason-${r.id}`}
                        value={reason}
                        maxLength={500}
                        onChange={(e) => setReason(e.target.value)}
                        className="flex-1 border border-slate-300 rounded-md px-2 py-1 text-sm"
                      />
                      <button
                        type="button"
                        disabled={!reason.trim()}
                        onClick={() => act(() => rejectLetter(r.id, reason.trim()), "Request rejected.")}
                        className="px-3 py-1 bg-red-600 text-white text-sm rounded-md disabled:opacity-50"
                      >
                        Confirm reject
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        {canIssue && canFindEmployees && (
        <section aria-labelledby="lr-direct">
          <h2 id="lr-direct" className="text-base font-semibold text-slate-900">
            Issue a letter
          </h2>
          <p className="text-sm text-slate-500 mb-3">
            For example a relieving or experience letter for someone whose last working day has passed.
          </p>
          <div className="flex gap-2 items-end mb-3">
            <div>
              <label htmlFor="lr-search" className="block text-sm text-slate-800 mb-1">
                Employee
              </label>
              <input
                id="lr-search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Name or code"
                className="border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
            </div>
            <label className="text-sm text-slate-700 flex items-center gap-1 pb-2">
              <input type="checkbox" checked={former} onChange={(e) => setFormer(e.target.checked)} />
              Only former employees
            </label>
            <button type="button" onClick={search} className="px-3 py-2 border border-slate-300 rounded-md text-sm">
              Find
            </button>
          </div>
          {found.length > 0 && (
            <select
              aria-label="Choose employee"
              value={employeeId}
              onChange={(e) => setEmployeeId(e.target.value)}
              className="mb-3 w-full max-w-sm border border-slate-300 rounded-md px-3 py-2 text-sm"
            >
              <option value="">Choose an employee</option>
              {found.map((e) => (
                <option key={e.id} value={e.id}>
                  {`${e.first_name} ${e.last_name ?? ""}`.trim()} ({e.employee_code})
                </option>
              ))}
            </select>
          )}
          <label htmlFor="lr-type" className="block text-sm text-slate-800 mb-1">
            Letter
          </label>
          <select
            id="lr-type"
            value={directType}
            onChange={(e) => setDirectType(e.target.value as LetterType | "")}
            className="mb-3 w-full max-w-sm border border-slate-300 rounded-md px-3 py-2 text-sm"
          >
            <option value="">Choose a letter</option>
            {types.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
          {directSpec?.needs_purpose && (
            <>
              <label htmlFor="lr-purpose" className="block text-sm text-slate-800 mb-1">
                What is it for?
              </label>
              <input
                id="lr-purpose"
                value={directPurpose}
                maxLength={300}
                onChange={(e) => setDirectPurpose(e.target.value)}
                className="mb-3 w-full max-w-sm border border-slate-300 rounded-md px-3 py-2 text-sm"
              />
            </>
          )}
          <div>
            <button
              type="button"
              disabled={!employeeId || !directType || (directSpec?.needs_purpose === true && !directPurpose.trim())}
              onClick={() =>
                act(
                  () => issueLetterDirectly(employeeId, directType as LetterType, directPurpose.trim() || null),
                  "Letter issued.",
                )
              }
              className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
            >
              Issue letter
            </button>
          </div>
        </section>
        )}
      </div>
    </div>
  );
}
