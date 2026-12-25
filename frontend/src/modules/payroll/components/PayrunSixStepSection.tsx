import { useCallback, useEffect, useState } from "react";
import { ManagePayments } from "./ManagePayments";
import { PayrollOutcome } from "./PayrollOutcome";
import { ManagePayslips } from "./ManagePayslips";
import { RunPaymentRecords } from "./RunPaymentRecords";
import { PayrunSixStepShell } from "./PayrunSixStepShell";
import { PayrunSummaryBand } from "./PayrunSummaryBand";
import { PayrunActivityRail } from "./PayrunActivityRail";
import {
  completeRunStep,
  fetchRunSteps,
  previewPayrollRun,
  recordFinalizeAborted,
  unlockPayrollRun,
} from "../api/payrunSteps";
import {
  getPayrollReadiness,
  refreshPayrollValidationLog,
  type PayrollRun,
} from "../api";
import { useCan } from "../../../app/useCan";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";

const MONTHS = [
  "JAN",
  "FEB",
  "MAR",
  "APR",
  "MAY",
  "JUN",
  "JUL",
  "AUG",
  "SEP",
  "OCT",
  "NOV",
  "DEC",
];

export interface PayrunSixStepSectionProps {
  run: PayrollRun;
  /** Approve the run once the readiness gate passes (the page's existing approve action). */
  onApprove: (runId: string) => Promise<void>;
  /** Reload the run detail after a change made here (preview, unlock). */
  onRunChanged: (runId: string) => Promise<void>;
  onReviewAll: () => void;
}

/**
 * Package 8b F1 (spec 8.9): the six-step shell as the run detail's working area, wired to
 * the server: step state from GET /payroll/runs/{id}/steps, completion, unlock, and the
 * readiness gate in front of Finalize.
 */
export function PayrunSixStepSection({
  run,
  onApprove,
  onRunChanged,
  onReviewAll,
}: PayrunSixStepSectionProps) {
  const { notify } = useToast();
  const canOperate = useCan("payroll.runs", "operate", "company");
  const canConfigure = useCan("payroll.runs", "configure", "company");
  const [completed, setCompleted] = useState<string[]>([]);
  const [components, setComponents] = useState<string[] | undefined>(undefined);
  const [abortMessage, setAbortMessage] = useState<string | null>(null);
  const [summaryKey, setSummaryKey] = useState(0);

  const load = useCallback(async () => {
    try {
      const res = await fetchRunSteps(run.id);
      setCompleted(res.steps.filter((s) => s.completed).map((s) => s.step_key));
      setComponents(res.statutory_components);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }, [run.id, notify]);

  useEffect(() => {
    void load();
  }, [load]);

  const isFinalized = run.status === "approved" || run.status === "paid";
  const periodLabel = `${MONTHS[run.month - 1]}-${run.year}`;

  async function handleCompleteStep(stepKey: string) {
    try {
      await completeRunStep(run.id, stepKey);
      await load();
      setSummaryKey((k) => k + 1);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }

  async function handlePreview() {
    try {
      await previewPayrollRun(run.id);
      await refreshPayrollValidationLog(run.month, run.year);
      await onRunChanged(run.id);
      setSummaryKey((k) => k + 1);
      notify("Preview refreshed.", "success");
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }

  async function handleFinalize() {
    setAbortMessage(null);
    try {
      const readiness = await getPayrollReadiness(run.month, run.year);
      if (!readiness.ready) {
        // P19: the aborted attempt is kept so the activity rail shows it in red.
        try {
          await recordFinalizeAborted(run.id);
        } catch {
          // Recording the attempt must never hide the abort message itself.
        }
        setSummaryKey((k) => k + 1);
        setAbortMessage(
          "Payroll finalization aborted. Fix the items under Review all employees → " +
            "Unprocessed Salaries, then finalize again.",
        );
        return;
      }
      await onApprove(run.id);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }

  async function handleUnlock(reason: string) {
    try {
      const res = await unlockPayrollRun(run.id, reason);
      notify(
        res.status === "pending"
          ? "Unlock request sent for approval."
          : "Payroll unlocked.",
        "success",
      );
      await onRunChanged(run.id);
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }

  return (
    <section aria-label="Six-step pay run" style={{ marginBottom: "1.25rem" }}>
      {abortMessage && (
        <div
          role="alert"
          className="mb-3 rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-sm text-rose-800"
        >
          {abortMessage}
        </div>
      )}
      <PayrunSummaryBand runId={run.id} reloadKey={summaryKey} />
      <div className="grid gap-4 lg:grid-cols-[1fr_18rem]">
        <div className="space-y-4">
          <PayrunSixStepShell
            periodLabel={periodLabel}
            runId={run.id}
            period={{ year: run.year, month: run.month }}
            isFinalized={isFinalized}
            finalizedAt={run.approved_at ? run.approved_at.slice(0, 10) : null}
            canOperate={canOperate}
            canConfigure={canConfigure}
            statutoryComponents={components}
            completedStepKeys={completed}
            onCompleteStep={handleCompleteStep}
            onPreview={handlePreview}
            onReviewAll={onReviewAll}
            onFinalize={handleFinalize}
            onUnlock={handleUnlock}
          />
        </div>
        <PayrunActivityRail runId={run.id} reloadKey={summaryKey} />
      </div>
      {/* Package 9: after Finalize, the outcome (Part A), then paying the run (Part B). */}
      {isFinalized && (
        <div className="mt-4 flex flex-col gap-4">
          <PayrollOutcome
            runId={run.id}
            periodLabel={periodLabel}
            paymentsAnchor="manage-payments"
            payslipsAnchor="manage-payslips"
          />
          <div id="manage-payslips">
            <ManagePayslips runId={run.id} periodLabel={periodLabel} canOperate={canOperate} />
          </div>
          <div id="manage-payments">
            <ManagePayments runId={run.id} periodLabel={periodLabel} canOperate={canOperate} />
          </div>
          <RunPaymentRecords runId={run.id} />
        </div>
      )}
    </section>
  );
}

export default PayrunSixStepSection;
