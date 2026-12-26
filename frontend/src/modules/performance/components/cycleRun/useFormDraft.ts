import { useState } from "react";
import { parseApiError } from "../../../../shared/api/errors";
import { saveForm, submitForm, type AppraisalForm } from "../../api/cycleRun";
import { entriesFrom, entriesToSend, type EntryMap } from "./FormSections";

/** The draft state every review form shares: entries, overall comment, document link,
 * save as draft and submit. Validation lives on the server; its message is shown as is. */
export function useFormDraft(form: AppraisalForm, onSaved: (f: AppraisalForm) => void) {
  const [entries, setEntries] = useState<EntryMap>(() => entriesFrom(form.sections));
  const [overall, setOverall] = useState(form.overall_comment ?? "");
  const [documentUrl, setDocumentUrl] = useState(form.document_url ?? "");
  const [finalBand, setFinalBand] = useState(form.final_band ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const editable = !form.locked && ["not_started", "draft", "returned"].includes(form.status);
  const body = () => ({
    entries: entriesToSend(entries),
    overall_comment: overall.trim() === "" ? null : overall,
    document_url: documentUrl.trim() === "" ? null : documentUrl.trim(),
    // Only the final reviewer of an unlocked cycle sends a band; blank keeps the calculated one.
    ...(form.may_override_band ? { final_band: finalBand === "" ? null : finalBand } : {}),
  });

  const run = async (submit: boolean, isAnonymous = false) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const next = submit
        ? await submitForm(form.cycle_id, form.form_type, form.employee_id, form.level_order, {
            ...body(),
            is_anonymous: isAnonymous,
          })
        : await saveForm(form.cycle_id, form.form_type, form.employee_id, form.level_order, body());
      setNotice(submit ? "Submitted." : "Draft saved.");
      onSaved(next);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  return {
    entries,
    setEntries,
    overall,
    setOverall,
    documentUrl,
    setDocumentUrl,
    finalBand,
    setFinalBand,
    busy,
    error,
    notice,
    editable,
    saveDraft: () => run(false),
    submit: (isAnonymous = false) => run(true, isAnonymous),
  };
}
