import React, { useState } from 'react';

export interface ImportColumnDef {
  key: string;
  label: string;
  required?: boolean;
}

export interface ImportPreviewRow {
  rowNumber: number;
  data: Record<string, string | number | null>;
  action: 'create' | 'overwrite' | 'error';
  errors?: string[];
}

export interface ImportValidationResult {
  rows: ImportPreviewRow[];
  validCount: number;
  errorCount: number;
}

export interface ImportCommitResult {
  importedCount: number;
  failedCount: number;
  errors?: Array<{ rowNumber: number; message: string }>;
}

export interface ImportWizardProps {
  title?: string;
  columns: ImportColumnDef[];
  instructions?: string[];
  onDownloadTemplate: () => Promise<void> | void;
  onValidate: (
    file: File,
    columnMapping: Record<string, string>
  ) => Promise<ImportValidationResult>;
  onCommit: (
    rows: ImportPreviewRow[],
    columnMapping: Record<string, string>
  ) => Promise<ImportCommitResult>;
  onComplete?: (result: ImportCommitResult) => void;
  onCancel?: () => void;
}

type SubStep = 'upload' | 'match' | 'preview';

const DEFAULT_INSTRUCTIONS = [
  'Download the Excel template pre-filled with the current rows.',
  'Edit values in the sheet without renaming the header columns.',
  'Upload the updated file. Re-importing overwrites previous imported values.',
  'Review the preview and fix any row errors before committing.',
];

export function ImportWizard({
  title = 'Import Data',
  columns,
  instructions = DEFAULT_INSTRUCTIONS,
  onDownloadTemplate,
  onValidate,
  onCommit,
  onComplete,
  onCancel,
}: ImportWizardProps) {
  const [subStep, setSubStep] = useState<SubStep>('upload');
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>(() =>
    Object.fromEntries(columns.map((c) => [c.key, c.label]))
  );
  const [preview, setPreview] = useState<ImportValidationResult | null>(null);
  const [commitResult, setCommitResult] = useState<ImportCommitResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null;
    setFile(selected);
    setError(null);
  };

  const handleProceedToMatch = () => {
    if (!file) {
      setError('Please select a file to upload.');
      return;
    }
    setError(null);
    setSubStep('match');
  };

  const handleValidate = async () => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const result = await onValidate(file, mapping);
      setPreview(result);
      setSubStep('preview');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation failed');
    } finally {
      setBusy(false);
    }
  };

  const handleCommit = async () => {
    if (!preview) return;
    setBusy(true);
    setError(null);
    try {
      const validRows = preview.rows.filter((r) => r.action !== 'error');
      const result = await onCommit(validRows, mapping);
      setCommitResult(result);
      onComplete?.(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import commit failed');
    } finally {
      setBusy(false);
    }
  };

  const steps: Array<{ key: SubStep; label: string; num: number }> = [
    { key: 'upload', label: 'Upload Template', num: 1 },
    { key: 'match', label: 'Match Columns', num: 2 },
    { key: 'preview', label: 'Preview Data', num: 3 },
  ];

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between border-b border-slate-200 pb-3">
        <h3 className="text-base font-semibold text-slate-900">{title}</h3>
        <div className="flex items-center gap-2 text-xs">
          {steps.map((s) => (
            <span
              key={s.key}
              className={`rounded-full px-2.5 py-1 font-medium ${
                subStep === s.key
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-100 text-slate-600'
              }`}
            >
              {s.num}. {s.label}
            </span>
          ))}
        </div>
      </div>

      {subStep === 'upload' && (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <div>
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Instructions
            </h4>
            <ol className="list-decimal space-y-1.5 pl-4 text-sm text-slate-700">
              {instructions.map((inst, idx) => (
                <li key={idx}>{inst}</li>
              ))}
            </ol>
            <div className="mt-4">
              <button
                type="button"
                onClick={onDownloadTemplate}
                className="text-sm font-medium text-indigo-600 underline hover:text-indigo-800"
              >
                Download Excel Template
              </button>
            </div>
            <div className="mt-4">
              <label className="block text-xs font-medium text-slate-600">
                Upload filled template (.xlsx / .csv)
              </label>
              <input
                type="file"
                accept=".xlsx,.xls,.csv"
                onChange={handleFileChange}
                aria-label="Upload template file"
                className="mt-1 block w-full text-sm text-slate-700 file:mr-3 file:rounded file:border-0 file:bg-indigo-50 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-indigo-700 hover:file:bg-indigo-100"
              />
            </div>
          </div>

          <div className="rounded-md border border-slate-200 bg-slate-50 p-3">
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Required & Optional Columns
            </h4>
            <ul className="space-y-1.5 text-sm">
              {columns.map((col) => (
                <li key={col.key} className="flex items-center justify-between">
                  <span className="text-slate-800">{col.label}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-xs ${
                      col.required
                        ? 'bg-rose-100 font-medium text-rose-700'
                        : 'bg-slate-200 text-slate-600'
                    }`}
                  >
                    {col.required ? 'Required' : 'Optional'}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {subStep === 'match' && (
        <div className="space-y-3">
          <p className="text-sm text-slate-600">
            Verify how your uploaded columns map to system fields.
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {columns.map((col) => (
              <div
                key={col.key}
                className="flex items-center justify-between rounded border border-slate-200 px-3 py-2 text-sm"
              >
                <span className="font-medium text-slate-700">
                  {col.label}
                  {col.required && <span className="ml-1 text-rose-600">*</span>}
                </span>
                <input
                  type="text"
                  value={mapping[col.key] ?? ''}
                  onChange={(e) =>
                    setMapping((prev) => ({ ...prev, [col.key]: e.target.value }))
                  }
                  aria-label={`Map column ${col.label}`}
                  className="w-44 rounded border border-slate-300 px-2 py-1 text-xs"
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {subStep === 'preview' && preview && (
        <div className="space-y-3">
          <div className="flex items-center justify-between text-sm">
            <span className="text-slate-700">
              Valid rows: <strong className="text-emerald-700">{preview.validCount}</strong> ·
              Errors: <strong className="text-rose-700">{preview.errorCount}</strong>
            </span>
          </div>

          <div className="max-h-64 overflow-auto rounded border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2">Row</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Data</th>
                  <th className="px-3 py-2">Errors</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {preview.rows.map((row) => (
                  <tr
                    key={row.rowNumber}
                    className={row.action === 'error' ? 'bg-rose-50' : ''}
                  >
                    <td className="px-3 py-2 font-mono">{row.rowNumber}</td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded px-1.5 py-0.5 font-medium ${
                          row.action === 'error'
                            ? 'bg-rose-100 text-rose-700'
                            : row.action === 'overwrite'
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-100 text-emerald-700'
                        }`}
                      >
                        {row.action}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-700">
                      {JSON.stringify(row.data)}
                    </td>
                    <td className="px-3 py-2 text-rose-700">
                      {row.errors?.join('; ') || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {commitResult && (
            <div
              className="rounded border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
              data-testid="import-commit-summary"
            >
              Imported {commitResult.importedCount} rows. Failed: {commitResult.failedCount}.
            </div>
          )}
        </div>
      )}

      {error && (
        <div className="mt-3 rounded border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">
          {error}
        </div>
      )}

      <div className="mt-4 flex items-center justify-between border-t border-slate-200 pt-3">
        <div>
          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
          )}
        </div>
        <div className="flex items-center gap-2">
          {subStep === 'match' && (
            <button
              type="button"
              onClick={() => setSubStep('upload')}
              className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
          )}
          {subStep === 'preview' && !commitResult && (
            <button
              type="button"
              onClick={() => setSubStep('match')}
              className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
          )}
          {subStep === 'upload' && (
            <button
              type="button"
              onClick={handleProceedToMatch}
              className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
            >
              Next: Match Columns
            </button>
          )}
          {subStep === 'match' && (
            <button
              type="button"
              onClick={handleValidate}
              disabled={busy}
              className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? 'Validating...' : 'Next: Preview Data'}
            </button>
          )}
          {subStep === 'preview' && !commitResult && (
            <button
              type="button"
              onClick={handleCommit}
              disabled={busy || (preview?.validCount ?? 0) === 0}
              className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {busy ? 'Importing...' : `Import ${preview?.validCount ?? 0} Rows`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export default ImportWizard;
