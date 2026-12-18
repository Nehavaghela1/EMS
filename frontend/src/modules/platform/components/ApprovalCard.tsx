import { useState, type ReactNode } from "react";
import { decideLeave, approveRegularizationRequest } from "../../time_leave/api";
import { reviewReimbursement } from "../../payroll/api";
import { approveGoal, rejectGoal } from "../../performance/api";
import { decideApproval } from "../api";
import { parseApiError } from "../../../shared/api/errors";

/**
 * Package UI-03 (Rule A7): one pending item, actioned where it is shown. Approve,
 * Reject and View all happen on the card; nothing navigates. Rejecting asks for a
 * reason, refuses an empty one, and sends it with the decision so it reaches the
 * requester. One component for every type; do not write a variant per type.
 */
export type ApprovalType = "leave" | "regularization" | "reimbursement" | "goal" | "request";

export const APPROVAL_TYPE_LABELS: Record<ApprovalType, string> = {
  leave: "Leave",
  regularization: "Attendance correction",
  reimbursement: "Reimbursement",
  goal: "Goal",
  request: "Request",
};

const ACCENTS: Record<ApprovalType, string> = {
  leave: "#2563eb",
  regularization: "#7c3aed",
  reimbursement: "#059669",
  goal: "#d97706",
  request: "#db2777",
};

/** The decision call for each type. `request` is a row of the approval engine's
 * inbox (profile changes, raises): its id is the approval request id. */
async function decide(type: ApprovalType, id: string, approve: boolean, reason: string): Promise<void> {
  switch (type) {
    case "leave":
      await decideLeave(id, approve ? "approved" : "rejected", approve ? undefined : reason);
      return;
    case "regularization":
      await approveRegularizationRequest(
        id,
        approve ? { status: "approved" } : { status: "rejected", rejection_reason: reason },
      );
      return;
    case "reimbursement":
      await reviewReimbursement(id, approve ? { action: "approve" } : { action: "reject", rejection_reason: reason });
      return;
    case "goal":
      if (approve) await approveGoal(id);
      else await rejectGoal(id, reason);
      return;
    case "request":
      await decideApproval(id, approve, approve ? null : reason);
      return;
  }
}

export interface ApprovalCardProps {
  type: ApprovalType;
  id: string;
  /** Who is asking, e.g. the employee's name. */
  title: string;
  /** One line: what is asked. */
  summary: string;
  /** What View reveals, in place. */
  details?: ReactNode;
  /** Called after a decision went through, with the outcome. */
  onDecided?: (outcome: "approved" | "rejected") => void;
}

export function ApprovalCard({ type, id, title, summary, details, onDecided }: ApprovalCardProps) {
  const [mode, setMode] = useState<"idle" | "rejecting">("idle");
  const [showDetails, setShowDetails] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<"approved" | "rejected" | null>(null);

  async function run(approve: boolean) {
    const clean = reason.trim();
    if (!approve && !clean) {
      setError("A reason is required to reject.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await decide(type, id, approve, clean);
      const outcome = approve ? "approved" : "rejected";
      setDone(outcome);
      onDecided?.(outcome);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const accent = ACCENTS[type];
  return (
    <article
      aria-label={`${APPROVAL_TYPE_LABELS[type]} from ${title}`}
      style={{
        border: "1px solid #e2e8f0",
        borderLeft: `4px solid ${accent}`,
        borderRadius: 10,
        padding: "0.75rem 0.9rem",
        background: "#ffffff",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", alignItems: "baseline" }}>
        <strong style={{ fontSize: "0.9rem" }}>{title}</strong>
        <span style={{ fontSize: "0.72rem", fontWeight: 700, color: accent, textTransform: "uppercase" }}>
          {APPROVAL_TYPE_LABELS[type]}
        </span>
      </div>
      <p style={{ margin: "0.25rem 0 0.5rem", fontSize: "0.84rem", color: "#475569" }}>{summary}</p>

      {showDetails && details && (
        <div role="region" aria-label="Details" style={{ fontSize: "0.82rem", color: "#334155", marginBottom: "0.5rem" }}>
          {details}
        </div>
      )}

      {done ? (
        <p role="status" style={{ margin: 0, fontWeight: 600, color: done === "approved" ? "#047857" : "#b91c1c" }}>
          {done === "approved" ? "Approved" : "Rejected"}
        </p>
      ) : mode === "rejecting" ? (
        <div style={{ display: "grid", gap: "0.4rem" }}>
          <label style={{ fontSize: "0.8rem", fontWeight: 600 }}>
            Reason for rejecting
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              rows={2}
              maxLength={500}
              style={{ display: "block", width: "100%", marginTop: 4 }}
            />
          </label>
          <div style={{ display: "flex", gap: "0.4rem" }}>
            <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => run(false)}>
              Confirm reject
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              disabled={busy}
              onClick={() => {
                setMode("idle");
                setError(null);
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
          <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => run(true)}>
            Approve
          </button>
          <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => setMode("rejecting")}>
            Reject
          </button>
          {details && (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              aria-expanded={showDetails}
              onClick={() => setShowDetails((v) => !v)}
            >
              {showDetails ? "Hide" : "View"}
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" style={{ margin: "0.4rem 0 0", fontSize: "0.8rem", color: "#b91c1c" }}>
          {error}
        </p>
      )}
    </article>
  );
}
