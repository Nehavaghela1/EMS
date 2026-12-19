import { useCallback, useEffect, useState } from 'react';
import { fetchStepRecords, type StepRecordRow } from '../api/payrunSteps';
import { PayrunSubStepRecords, SUB_STEP_SLUGS } from './PayrunSubStepRecords';
import { useToast } from '../../../app/toast-context';
import { parseApiError } from '../../../shared/api/errors';

export interface StepDefinition {
  key: string;
  title: string;
  subSteps: string[];
}

export interface PayrunStepModalProps {
  open: boolean;
  step: StepDefinition | null;
  periodLabel: string;
  readOnly?: boolean;
  /** 8b F6: with a run, each sub-step lists its live records from the server. */
  runId?: string;
  period?: { year: number; month: number };
  onClose: () => void;
  onCompleteStep: (stepKey: string) => Promise<void>;
}

export function PayrunStepModal({
  open,
  step,
  periodLabel,
  readOnly = false,
  runId,
  period,
  onClose,
  onCompleteStep,
}: PayrunStepModalProps) {
  const { notify } = useToast();
  const [subIndex, setSubIndex] = useState(0);
  const [saving, setSaving] = useState(false);
  const [records, setRecords] = useState<Record<string, StepRecordRow[]> | null>(null);
  const stepKey = open && step ? step.key : null;

  const loadRecords = useCallback(async () => {
    if (!runId || !stepKey) return;
    try {
      const res = await fetchStepRecords(runId, stepKey);
      setRecords(res.sub_steps);
    } catch (err) {
      notify(parseApiError(err).message, 'error');
    }
  }, [runId, stepKey, notify]);

  useEffect(() => {
    setRecords(null);
    void loadRecords();
  }, [loadRecords]);

  if (!open || !step) return null;

  const subSteps = step.subSteps.length > 0 ? step.subSteps : ['Review'];
  const isLast = subIndex >= subSteps.length - 1;
  const currentSubStep = subSteps[subIndex] ?? subSteps[0];
  const currentSlug =
    step.key === 'statutory_overrides'
      ? currentSubStep
      : (SUB_STEP_SLUGS[step.key]?.[subIndex] ?? '');

  const handleSaveAndContinue = async () => {
    if (isLast) {
      setSaving(true);
      try {
        await onCompleteStep(step.key);
        setSubIndex(0);
        onClose();
      } finally {
        setSaving(false);
      }
    } else {
      setSubIndex((i) => i + 1);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`${step.title}: ${periodLabel}`}
    >
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <h2 className="text-lg font-semibold text-slate-900">
            {step.title}: {periodLabel}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
            aria-label="Close modal"
          >
            ✕
          </button>
        </div>

        <div className="flex flex-wrap gap-2 border-b border-slate-100 bg-slate-50 px-6 py-3">
          {subSteps.map((label, idx) => (
            <button
              key={label}
              type="button"
              onClick={() => setSubIndex(idx)}
              className={`rounded-full px-3 py-1 text-xs font-medium ${
                idx === subIndex
                  ? 'bg-indigo-600 text-white'
                  : idx < subIndex
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-white text-slate-600 border border-slate-200'
              }`}
            >
              {idx + 1}. {label}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto p-6">
          <h3 className="mb-3 text-sm font-semibold text-slate-800">{currentSubStep}</h3>
          {records === null ? (
            <p className="text-sm text-slate-500">{runId ? 'Loading records…' : 'No run selected.'}</p>
          ) : (
            <PayrunSubStepRecords
              slug={currentSlug}
              stepKey={step.key}
              rows={records[currentSlug] ?? []}
              period={period ?? { year: 0, month: 0 }}
              readOnly={readOnly}
              onChanged={loadRecords}
            />
          )}
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 px-6 py-4">
          <button
            type="button"
            onClick={() => (subIndex > 0 ? setSubIndex((i) => i - 1) : onClose())}
            className="rounded border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            {subIndex > 0 ? 'Back' : 'Cancel'}
          </button>

          {!readOnly && (
            <button
              type="button"
              onClick={handleSaveAndContinue}
              disabled={saving}
              className="rounded bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {saving ? 'Saving...' : isLast ? 'Save & Complete Step' : 'Save & Continue'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default PayrunStepModal;
