export interface StepGateItem {
  key: string;
  title: string;
  description?: string;
  completed: boolean;
  lastChangedBy?: string | null;
  lastChangedAt?: string | null;
  badgeText?: string | null;
  disabled?: boolean;
}

export interface StepGateProps {
  steps: StepGateItem[];
  onOpenStep: (stepKey: string) => void;
  primaryActionLabel: string;
  onPrimaryAction: () => void;
  primaryActionDisabledReason?: string;
  primaryActionVisible?: boolean;
  primaryActionLoading?: boolean;
  columns?: 2 | 3;
}

export function StepGate({
  steps,
  onOpenStep,
  primaryActionLabel,
  onPrimaryAction,
  primaryActionDisabledReason,
  primaryActionVisible = true,
  primaryActionLoading = false,
  columns = 2,
}: StepGateProps) {
  const totalCount = steps.length;
  const completedCount = steps.filter((s) => s.completed).length;
  const allComplete = totalCount > 0 && completedCount === totalCount;
  const progressPct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0;

  const disabledReason =
    primaryActionDisabledReason ||
    (!allComplete
      ? `Complete all ${totalCount} steps (${completedCount} of ${totalCount} done) to continue.`
      : undefined);

  const gridCols = columns === 3 ? 'md:grid-cols-3' : 'md:grid-cols-2';

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-slate-600">
          <span>
            Progress: {completedCount} of {totalCount} steps completed
          </span>
          <span>{progressPct}%</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
          <div
            className="h-full rounded-full bg-emerald-600 transition-all"
            style={{ width: `${progressPct}%` }}
            role="progressbar"
            aria-valuenow={completedCount}
            aria-valuemin={0}
            aria-valuemax={totalCount}
          />
        </div>
      </div>

      <div className={`grid grid-cols-1 gap-4 ${gridCols}`}>
        {steps.map((step, index) => (
          <button
            key={step.key}
            type="button"
            disabled={step.disabled}
            onClick={() => onOpenStep(step.key)}
            className={`flex flex-col justify-between rounded-lg border p-4 text-left transition hover:border-indigo-400 hover:shadow-sm disabled:cursor-not-allowed disabled:opacity-60 ${
              step.completed
                ? 'border-emerald-200 bg-emerald-50/40'
                : 'border-slate-200 bg-white'
            }`}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-700">
                    {index + 1}
                  </span>
                  <span className="font-semibold text-slate-900">{step.title}</span>
                </div>
                {step.description && (
                  <p className="mt-1.5 text-xs text-slate-600">{step.description}</p>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                {step.badgeText && (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                    {step.badgeText}
                  </span>
                )}
                <span
                  aria-label={step.completed ? `${step.title} completed` : `${step.title} pending`}
                  className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
                    step.completed
                      ? 'bg-emerald-600 text-white'
                      : 'border border-slate-300 bg-white text-slate-400'
                  }`}
                >
                  {step.completed ? '✓' : ''}
                </span>
              </div>
            </div>

            <div className="mt-3 border-t border-slate-100 pt-2 text-xs text-slate-500">
              {step.lastChangedBy ? (
                <span>
                  Last changed by {step.lastChangedBy}
                  {step.lastChangedAt ? ` · ${step.lastChangedAt}` : ''}
                </span>
              ) : step.completed ? (
                <span>Completed</span>
              ) : (
                <span>Not started yet</span>
              )}
            </div>
          </button>
        ))}
      </div>

      {primaryActionVisible && (
        <div className="flex justify-end">
          <span title={!allComplete || primaryActionDisabledReason ? disabledReason : undefined}>
            <button
              type="button"
              onClick={onPrimaryAction}
              disabled={!allComplete || Boolean(primaryActionDisabledReason) || primaryActionLoading}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600"
            >
              {primaryActionLoading ? 'Processing...' : primaryActionLabel}
            </button>
          </span>
        </div>
      )}
    </div>
  );
}

export default StepGate;
