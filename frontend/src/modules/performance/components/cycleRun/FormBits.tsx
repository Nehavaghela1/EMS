import type { ReactNode } from "react";
import type { AppraisalForm } from "../../api/cycleRun";

const STATUS_TEXT: Record<string, string> = {
  not_started: "Not started",
  draft: "Draft",
  submitted: "Submitted",
  pending_approval: "Waiting for approval",
  returned: "Returned to you",
  approved: "Approved",
};

export const statusText = (s: string) => STATUS_TEXT[s] ?? s;

export function StatusPill({ status }: { status: string }) {
  const tone =
    status === "approved" || status === "submitted"
      ? "bg-success-bg text-success"
      : status === "returned"
        ? "bg-danger-bg text-danger"
        : status === "pending_approval"
          ? "bg-warning-bg text-warning"
          : "bg-surface-subtle text-text-secondary";
  return <span className={`rounded-control px-2 py-1 text-caption font-medium ${tone}`}>{statusText(status)}</span>;
}

/** Messages shown above any form: a lock, a return, an error, a saved notice. */
export function FormMessages({
  form,
  error,
  notice,
}: {
  form: AppraisalForm;
  error: string | null;
  notice: string | null;
}) {
  return (
    <>
      {form.locked && form.locked_reason && (
        <p role="status" className="m-0 rounded-card bg-warning-bg px-4 py-3 text-body text-warning">
          {form.locked_reason}
        </p>
      )}
      {form.status === "returned" && form.return_reason && (
        <p role="status" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          Returned to you to redo: {form.return_reason}
        </p>
      )}
      {error && (
        <p role="alert" className="m-0 rounded-card bg-danger-bg px-4 py-3 text-body text-danger">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="m-0 rounded-card bg-success-bg px-4 py-3 text-body text-success">
          {notice}
        </p>
      )}
    </>
  );
}

/** The score line: shown only when the server computed it and did not hide it. */
export function ScoreLine({ score, hidden, label }: { score: string | null; hidden: boolean; label: string }) {
  if (hidden) return <span className="text-caption text-text-secondary">{label}: hidden in this cycle</span>;
  if (score === null) return null;
  return (
    <span className="text-body text-text-primary">
      {label}: <strong>{score}</strong>
    </span>
  );
}

export function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-caption text-text-secondary">
        {label}
      </label>
      {children}
    </div>
  );
}

export const FIELD_CLASS = "w-full rounded-control border border-border bg-surface px-3 py-2 text-body";
