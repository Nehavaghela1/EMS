import { useState, useEffect, type ReactNode } from 'react';

export type OverrideScope = 'this_period_only' | 'standing';

/** What `renderInput` receives: the draft override as text, and how to change it. */
export interface OverrideInputProps {
  value: string;
  onChange: (next: string) => void;
  disabled: boolean;
}

export interface OverrideFieldProps {
  label?: string;
  systemValue: string | number;
  overrideValue: string | number | null | undefined;
  finalValue: string | number;
  comment?: string | null;
  scope: OverrideScope;
  actorName?: string | null;
  updatedAt?: string | null;
  disabled?: boolean;
  saving?: boolean;
  onSave: (payload: { overrideValue: string | null; comment: string }) => Promise<void> | void;
  onDelete?: () => Promise<void> | void;
  /** A typed control in place of the plain text box (package 11: a setting's own
   * dropdown, number or checkboxes). The draft stays text either way. */
  renderInput?: (props: OverrideInputProps) => ReactNode;
  /** Whether a comment must be given before saving (default true). */
  commentRequired?: boolean;
  /** Labels for the two read-only boxes; defaults suit payroll overrides. */
  systemLabel?: string;
  saveLabel?: string;
}

export function OverrideField({
  label,
  systemValue,
  overrideValue,
  finalValue,
  comment: initialComment = '',
  scope,
  actorName,
  updatedAt,
  disabled = false,
  saving = false,
  onSave,
  onDelete,
  renderInput,
  commentRequired = true,
  systemLabel = 'System-computed',
  saveLabel = 'Save override',
}: OverrideFieldProps) {
  const [draftOverride, setDraftOverride] = useState<string>(
    overrideValue !== null && overrideValue !== undefined ? String(overrideValue) : ''
  );
  const [draftComment, setDraftComment] = useState<string>(initialComment ?? '');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraftOverride(
      overrideValue !== null && overrideValue !== undefined ? String(overrideValue) : ''
    );
  }, [overrideValue]);

  useEffect(() => {
    setDraftComment(initialComment ?? '');
  }, [initialComment]);

  const hasOverride = overrideValue !== null && overrideValue !== undefined && String(overrideValue) !== '';
  const scopeLabel = scope === 'this_period_only' ? 'this period only' : 'standing';

  const handleSave = async () => {
    const trimmedComment = draftComment.trim();
    if (commentRequired && !trimmedComment) {
      setError('Comment is required to save an override.');
      return;
    }
    setError(null);
    const trimmedOverride = draftOverride.trim();
    await onSave({
      overrideValue: trimmedOverride === '' ? null : trimmedOverride,
      comment: trimmedComment,
    });
  };

  const handleDelete = async () => {
    if (!onDelete) return;
    setError(null);
    await onDelete();
  };

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm shadow-sm">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {label && <span className="font-medium text-slate-800">{label}</span>}
          <span
            className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700"
            data-testid="override-scope"
          >
            {scopeLabel}
          </span>
        </div>
        {(actorName || updatedAt) && (
          <div className="text-xs text-slate-500" data-testid="override-audit">
            {actorName ? `By ${actorName}` : ''}
            {actorName && updatedAt ? ' · ' : ''}
            {updatedAt ? updatedAt : ''}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <div className="text-xs font-medium text-slate-500">{systemLabel}</div>
          <div
            className="mt-1 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-slate-700"
            data-testid="override-system-value"
          >
            {systemValue}
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600">
            {renderInput ? 'Override value' : 'Override (empty = no override)'}
          </label>
          {renderInput ? (
            <div className="mt-1">
              {renderInput({
                value: draftOverride,
                onChange: setDraftOverride,
                disabled: disabled || saving,
              })}
            </div>
          ) : (
            <input
              type="text"
              value={draftOverride}
              disabled={disabled || saving}
              onChange={(e) => setDraftOverride(e.target.value)}
              placeholder="No override"
              aria-label="Override value"
              className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 font-mono text-slate-900 focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
            />
          )}
        </div>

        <div>
          <div className="text-xs font-medium text-slate-500">Final value</div>
          <div
            className="mt-1 rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono font-semibold text-slate-900"
            data-testid="override-final-value"
          >
            {finalValue}
          </div>
        </div>
      </div>

      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label className="block text-xs font-medium text-slate-600">
            {commentRequired ? <>Comment <span className="text-rose-600">*</span></> : "Note (optional)"}
          </label>
          <input
            type="text"
            value={draftComment}
            disabled={disabled || saving}
            onChange={(e) => {
              setDraftComment(e.target.value);
              if (error) setError(null);
            }}
            placeholder={commentRequired ? "Reason for override (required)" : "Why this scope differs"}
            aria-label="Override comment"
            className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-slate-900 focus:border-indigo-500 focus:outline-none disabled:bg-slate-100"
          />
        </div>

        {!disabled && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleSave}
              disabled={saving || (commentRequired && !draftComment.trim())}
              className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {saving ? 'Saving...' : saveLabel}
            </button>
            {hasOverride && onDelete && (
              <button
                type="button"
                onClick={handleDelete}
                disabled={saving}
                className="rounded border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                Delete override
              </button>
            )}
          </div>
        )}
      </div>

      {error && (
        <div className="mt-2 text-xs font-medium text-rose-600" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export default OverrideField;
