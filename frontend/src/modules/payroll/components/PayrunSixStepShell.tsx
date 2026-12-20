import { useState } from 'react';
import { StepGate, type StepGateItem } from '../../../shared/components/StepGate';
import { PayrunStepModal, type StepDefinition } from './PayrunStepModal';

export const PAYRUN_STEP_DEFINITIONS: StepDefinition[] = [
  {
    key: 'leaves_attendance',
    title: 'Leaves, Attendance & Daily Wages',
    subSteps: ['Leave Applied', 'No Attendance', 'LOP Summary', 'LOP Reversal'],
  },
  {
    key: 'new_joinees_exits',
    title: 'New Joinees & Exits',
    subSteps: ['New Joinees', 'Employee in Exit Process', 'Full & Final Settlement'],
  },
  {
    key: 'bonus_revisions_overtime',
    title: 'Bonus, Salary Revisions & Overtime',
    subSteps: ['Bonus', 'Salary Revision', 'Overtime Payment', 'Shift Allowance'],
  },
  {
    key: 'reimbursement_adhoc',
    title: 'Reimbursement, Adhoc Payment, Deduction',
    subSteps: ['Salary Component Claim', 'Expenses', 'Adhoc Payments', 'Adhoc Deductions'],
  },
  {
    key: 'holds_arrears',
    title: 'Salaries on Hold & Arrears',
    subSteps: ['Salary Processing on Hold', 'Salary Payout on Hold', 'Arrears'],
  },
  {
    key: 'statutory_overrides',
    title: 'Override',
    subSteps: ['PT', 'EPF', 'ESI', 'TDS', 'LWF'],
  },
];

export interface PayrunSixStepShellProps {
  periodLabel: string;
  /** 8b F6: the run whose sub-step records the step modals list. */
  runId?: string;
  period?: { year: number; month: number };
  isFinalized: boolean;
  finalizedBy?: string | null;
  finalizedAt?: string | null;
  canOperate: boolean;
  canConfigure: boolean;
  statutoryComponents?: string[];
  completedStepKeys: string[];
  onCompleteStep: (stepKey: string) => Promise<void>;
  onPreview: () => Promise<void>;
  onReviewAll: () => void;
  onFinalize: () => Promise<void>;
  onUnlock?: (reason: string) => Promise<void>;
}

export function PayrunSixStepShell({
  periodLabel,
  runId,
  period,
  isFinalized,
  finalizedBy,
  finalizedAt,
  canOperate,
  canConfigure,
  statutoryComponents,
  completedStepKeys,
  onCompleteStep,
  onPreview,
  onReviewAll,
  onFinalize,
  onUnlock,
}: PayrunSixStepShellProps) {
  const [activeStepKey, setActiveStepKey] = useState<string | null>(null);
  const [unlockOpen, setUnlockOpen] = useState(false);
  const [unlockReason, setUnlockReason] = useState('');

  const stepDefs = PAYRUN_STEP_DEFINITIONS.map((def) =>
    def.key === 'statutory_overrides' && statutoryComponents
      ? {
          ...def,
          title:
            statutoryComponents.length > 0
              ? `Override (${statutoryComponents.join(', ')})`
              : 'Override',
          subSteps: statutoryComponents,
        }
      : def
  );

  const gateItems: StepGateItem[] = stepDefs.map((def) => ({
    key: def.key,
    title: def.title,
    description: def.subSteps.join(' · ') || 'No statutory components configured',
    completed:
      completedStepKeys.includes(def.key) ||
      (def.key === 'statutory_overrides' && def.subSteps.length === 0),
  }));

  const activeStep = stepDefs.find((s) => s.key === activeStepKey) ?? null;

  if (isFinalized) {
    return (
      <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="rounded-full bg-emerald-600 px-2.5 py-0.5 text-xs font-semibold text-white">
              FINALIZED
            </span>
            <span className="text-sm font-medium text-slate-800">
              {periodLabel}
              {finalizedBy ? ` · Finalized by ${finalizedBy}` : ''}
              {finalizedAt ? ` on ${finalizedAt}` : ''}
            </span>
          </div>
          {canConfigure && onUnlock && (
            <button
              type="button"
              onClick={() => setUnlockOpen(true)}
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Unlock
            </button>
          )}
        </div>

        {unlockOpen && onUnlock && (
          <div className="mt-3 flex items-center gap-2 border-t border-emerald-200 pt-3">
            <input
              type="text"
              value={unlockReason}
              onChange={(e) => setUnlockReason(e.target.value)}
              placeholder="Reason for unlocking (required)"
              aria-label="Unlock reason"
              className="flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            />
            <button
              type="button"
              disabled={!unlockReason.trim()}
              onClick={async () => {
                await onUnlock(unlockReason.trim());
                setUnlockOpen(false);
                setUnlockReason('');
              }}
              className="rounded bg-rose-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
            >
              Confirm Unlock
            </button>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
        Nothing saved in a step reaches the summary figures until{' '}
        <strong>Preview Run Payroll</strong> runs.
      </div>

      <StepGate
        steps={gateItems}
        columns={2}
        onOpenStep={(key) => setActiveStepKey(key)}
        primaryActionLabel="Finalize Payroll"
        primaryActionVisible={canOperate}
        onPrimaryAction={onFinalize}
      />

      {canOperate && (
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onPreview}
            className="rounded border border-indigo-600 bg-white px-4 py-2 text-sm font-medium text-indigo-600 hover:bg-indigo-50"
          >
            Preview Run Payroll
          </button>
          <button
            type="button"
            onClick={onReviewAll}
            className="rounded border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Review all employees
          </button>
        </div>
      )}

      <PayrunStepModal
        open={Boolean(activeStep)}
        step={activeStep}
        periodLabel={periodLabel}
        runId={runId}
        period={period}
        readOnly={!canOperate}
        onClose={() => setActiveStepKey(null)}
        onCompleteStep={onCompleteStep}
      />
    </div>
  );
}

export default PayrunSixStepShell;
