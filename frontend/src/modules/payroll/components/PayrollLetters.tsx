import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { useMoney } from "../../../shared/hooks/useMoney";
import {
  downloadEmployeeBonusLetter,
  downloadEmployeeRevisionLetter,
  downloadFinalSettlementStatement,
  downloadMyBonusLetter,
  downloadMyRevisionLetter,
  listEmployeeBonuses,
  listEmployeeRevisions,
  listMyBonuses,
  listMyRevisions,
  type BonusLetterItem,
  type PayrollPortal,
  type SalaryRevisionItem,
} from "../api";
import { triggerBlobDownload } from "../utils";

/**
 * Payroll letters in the company's templates (Settings → Payroll → Payslip and letter
 * templates): salary revision letters and bonus letters. An employee sees their own
 * where the company allows it (Employee payroll portal setting); HR sees anyone's.
 */

/** The notice HR set for the payslips page, and whom to ask about pay. */
export function PayrollPortalBanner({ portal }: { portal: PayrollPortal | null }) {
  if (!portal || (!portal.banner_message && !portal.contact_name && !portal.contact_email)) return null;
  return (
    <div className="no-print flex flex-col gap-2">
      {portal.banner_message && (
        <div role="note" aria-label="Payroll notice" className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900 whitespace-pre-line">
          {portal.banner_message}
        </div>
      )}
      {(portal.contact_name || portal.contact_email) && (
        <p className="text-xs text-slate-500">
          Questions about your pay? Contact{" "}
          {portal.contact_name && <strong className="text-slate-700">{portal.contact_name}</strong>}
          {portal.contact_name && portal.contact_email && " at "}
          {portal.contact_email && (
            <a className="text-indigo-600 hover:underline" href={`mailto:${portal.contact_email}`}>
              {portal.contact_email}
            </a>
          )}
          .
        </p>
      )}
    </div>
  );
}

type LetterKind = "revision" | "bonus";

interface LetterRow {
  id: string;
  /** The amount the title names: the new yearly CTC, or the bonus. */
  amount: string;
  /** The previous yearly CTC (revisions only). */
  previous: string | null;
  label: string | null;
  date: string;
}

function useLetters(kind: LetterKind, employeeId?: string) {
  const [rows, setRows] = useState<LetterRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setError(null);
      setRows(null);
      try {
        let next: LetterRow[];
        if (kind === "revision") {
          const items: SalaryRevisionItem[] = employeeId
            ? await listEmployeeRevisions(employeeId)
            : await listMyRevisions();
          next = items.map((r) => ({
            id: r.id,
            amount: r.ctc,
            previous: r.previous_ctc,
            label: r.revision_reason,
            date: r.effective_from,
          }));
        } else {
          const items: BonusLetterItem[] = employeeId
            ? await listEmployeeBonuses(employeeId)
            : await listMyBonuses();
          next = items.map((b) => ({ id: b.id, amount: b.amount, previous: null, label: b.label, date: b.month }));
        }
        if (!cancelled) setRows(next);
      } catch (err) {
        if (!cancelled) setError(parseApiError(err).message);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [kind, employeeId]);

  return { rows, error };
}

interface LettersListProps {
  kind: LetterKind;
  /** HR view of one employee; omitted for the signed-in employee's own letters. */
  employeeId?: string;
  employeeName?: string;
}

export function PayrollLettersList({ kind, employeeId, employeeName }: LettersListProps) {
  const { rows, error } = useLetters(kind, employeeId);
  const { money } = useMoney();
  const [downloading, setDownloading] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const noun = kind === "revision" ? "salary revision letter" : "bonus letter";

  async function download(row: LetterRow) {
    setDownloading(row.id);
    setDownloadError(null);
    try {
      const blob =
        kind === "revision"
          ? employeeId
            ? await downloadEmployeeRevisionLetter(employeeId, row.id)
            : await downloadMyRevisionLetter(row.id)
          : employeeId
            ? await downloadEmployeeBonusLetter(employeeId, row.id)
            : await downloadMyBonusLetter(row.id);
      const who = (employeeName ?? "").replace(/\s+/g, "_");
      const prefix = kind === "revision" ? "Salary_Revision_Letter" : "Bonus_Letter";
      triggerBlobDownload(blob, `${prefix}${who ? `_${who}` : ""}_${row.date}.pdf`);
    } catch (err) {
      setDownloadError(parseApiError(err).message);
    } finally {
      setDownloading(null);
    }
  }

  if (error) {
    return (
      <p role="alert" className="text-sm text-slate-600 border border-slate-200 rounded-md px-4 py-3 bg-white">
        {error}
      </p>
    );
  }
  if (!rows) return <p className="text-sm text-slate-400">Loading…</p>;
  if (rows.length === 0) {
    return (
      <p className="text-sm text-slate-500 border border-dashed border-slate-200 rounded-md px-4 py-6 text-center bg-white">
        No {noun}s yet.
      </p>
    );
  }
  return (
    <div>
      {downloadError && (
        <p role="alert" className="mb-2 text-sm text-red-700 border border-red-200 rounded-md px-3 py-2">
          {downloadError}
        </p>
      )}
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white" aria-label={`${noun}s`}>
        {rows.map((row) => (
          <li key={row.id} className="flex items-center justify-between gap-3 px-4 py-3">
            <div>
              <p className="text-sm font-medium text-slate-900">
                {kind === "revision" ? `Salary revised to ${money(row.amount)} a year` : row.label}
              </p>
              <p className="text-xs text-slate-500">
                {kind === "revision" ? `Effective ${formatDate(row.date)}` : formatDate(row.date)}
                {kind === "bonus" && ` · ${money(row.amount)}`}
                {kind === "revision" && row.previous && ` · from ${money(row.previous)}`}
                {kind === "revision" && !row.previous && row.label && ` · ${row.label}`}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void download(row)}
              disabled={downloading === row.id}
              aria-label={`Download ${noun} ${formatDate(row.date)}`}
              className="px-3 py-1.5 text-xs font-medium rounded-md border border-slate-300 text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              {downloading === row.id ? "Downloading…" : "Download PDF"}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** HR: an employee's payroll letters, on the employee's Salary tab. */
export function EmployeePayrollLettersCard({ employeeId, employeeName }: { employeeId: string; employeeName?: string }) {
  return (
    <section aria-labelledby="payroll-letters-title" className="rounded-xl border border-slate-200 bg-slate-50/50 p-5">
      <h3 id="payroll-letters-title" className="text-base font-semibold text-slate-900 mb-1">
        Payroll letters
      </h3>
      <p className="text-sm text-slate-500 mb-4">
        Printed in the company's templates. Change how they look under Settings → Payroll → Payslip and letter templates.
      </p>
      <h4 className="text-sm font-semibold text-slate-700 mb-2">Salary revision letters</h4>
      <PayrollLettersList kind="revision" employeeId={employeeId} employeeName={employeeName} />
      <h4 className="text-sm font-semibold text-slate-700 mt-5 mb-2">Bonus letters</h4>
      <PayrollLettersList kind="bonus" employeeId={employeeId} employeeName={employeeName} />
    </section>
  );
}

/** HR: the full and final settlement statement, in the final settlement template. */
export function FinalSettlementDownloadButton({ employeeId, employeeName }: { employeeId: string; employeeName?: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      const blob = await downloadFinalSettlementStatement(employeeId);
      const who = (employeeName ?? "").replace(/\s+/g, "_");
      triggerBlobDownload(blob, `Final_Settlement${who ? `_${who}` : ""}.pdf`);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-end gap-1">
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void download()} disabled={busy}>
        {busy ? "Preparing…" : "Download statement (PDF)"}
      </button>
      {error && (
        <span role="alert" className="text-xs text-red-700">
          {error}
        </span>
      )}
    </span>
  );
}
