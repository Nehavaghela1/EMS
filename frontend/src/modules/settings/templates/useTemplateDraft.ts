import { useMemo, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  previewDocumentTemplate,
  resetDocumentTemplate,
  saveDocumentTemplate,
  type DocumentKind,
  type DocumentLayout,
  type DocumentOptions,
} from "../../payroll/api";
import { triggerBlobDownload } from "../../payroll/utils";

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** One template being edited: the saved options, the unsaved changes on top, and the
 * actions that save, reset and download the real PDF of the unsaved draft. Only the
 * changed options (and the name, when renamed) are ever sent. */
export function useTemplateDraft(
  kind: DocumentKind,
  layout: DocumentLayout,
  onSaved: (updated: DocumentKind, message: string) => void,
) {
  const savedName = layout.name ?? layout.label;
  const [changes, setChanges] = useState<DocumentOptions>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const draft = useMemo<DocumentOptions>(
    () => ({ ...layout.options, name: savedName, ...changes }),
    [layout.options, savedName, changes],
  );
  const dirty = Object.keys(changes).length > 0;
  /** The options part of the change: what the previews draw. */
  const optionChanges = useMemo(() => {
    const out: DocumentOptions = { ...changes };
    delete out.name;
    return out;
  }, [changes]);

  function set(key: string, value: DocumentOptions[string]) {
    setChanges((prev) => {
      const next = { ...prev };
      const saved = key === "name" ? savedName : layout.options[key];
      if (same(saved, value)) delete next[key];
      else next[key] = value;
      return next;
    });
  }

  async function run(action: () => Promise<DocumentKind>, message: string) {
    setBusy(true);
    setError(null);
    try {
      const updated = await action();
      setChanges({});
      onSaved(updated, message);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const title = `${kind.label} – ${String(draft.name || layout.label)}`;
  return {
    draft,
    changes,
    optionChanges,
    dirty,
    busy,
    error,
    setError,
    set,
    discard: () => setChanges({}),
    save: () => run(() => saveDocumentTemplate(kind.kind, layout.layout, changes), `${title} saved.`),
    reset: () =>
      run(
        () => resetDocumentTemplate(kind.kind, layout.layout),
        `${title} is back to its starting values.`,
      ),
    async downloadPdf() {
      setError(null);
      try {
        const blob = await previewDocumentTemplate(kind.kind, layout.layout, optionChanges);
        triggerBlobDownload(blob, `${title} (sample).pdf`);
      } catch (err) {
        setError(parseApiError(err).message);
      }
    },
  };
}

export type TemplateDraft = ReturnType<typeof useTemplateDraft>;
