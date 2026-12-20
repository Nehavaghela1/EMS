import { Button, Card } from "../../../../shared/ui";
import type { AppraisalForm } from "../../api/cycleRun";
import { EditableSections } from "./FormSections";
import { FIELD_CLASS, Field, FormMessages, ScoreLine, StatusPill } from "./FormBits";
import { useFormDraft } from "./useFormDraft";

/** Screen 42 — the self-appraisal (C1). A header with the cycle, the deadline and the
 * guideline document; a self-appraisal document; one section per enabled module in the
 * configured order; save as draft, and submit. */
export function SelfAppraisalForm({
  form,
  onSaved,
  onRequestExtension,
}: {
  form: AppraisalForm;
  onSaved: (f: AppraisalForm) => void;
  onRequestExtension: () => void;
}) {
  const d = useFormDraft(form, onSaved);
  return (
    <div className="flex flex-col gap-6">
      <Card
        title={`Self appraisal — ${form.cycle_name}`}
        description={form.deadline ? `Submit by ${form.deadline}` : "Open for the whole process period"}
        actions={<StatusPill status={form.status} />}
      >
        <div className="flex flex-wrap items-center gap-4">
          {form.guideline_document_url && (
            <a href={form.guideline_document_url} className="text-body text-accent" target="_blank" rel="noreferrer">
              Read the guideline document
            </a>
          )}
          <ScoreLine score={form.score} hidden={form.score_hidden} label="Your score" />
        </div>
        <FormMessages form={form} error={d.error} notice={d.notice} />
        {form.locked && form.status !== "submitted" && form.locked_reason?.includes("ended") && (
          <div>
            <Button variant="secondary" onClick={onRequestExtension}>
              Request an extension
            </Button>
          </div>
        )}
      </Card>

      <Card title="Your appraisal">
        <EditableSections
          sections={form.sections}
          entries={d.entries}
          onChange={d.setEntries}
          ratingMax={form.rating_max}
          ratingStep={form.rating_step}
          minCommentLength={form.min_comment_length}
          disabled={!d.editable || d.busy}
        />
      </Card>

      <Card title="Anything else">
        <Field id="self-document" label="Self-appraisal document (a stored file link)">
          <input
            id="self-document"
            className={FIELD_CLASS}
            value={d.documentUrl}
            disabled={!d.editable || d.busy}
            onChange={(e) => d.setDocumentUrl(e.target.value)}
          />
        </Field>
        <Field id="self-overall" label="Overall comment">
          <textarea
            id="self-overall"
            rows={3}
            className={FIELD_CLASS}
            value={d.overall}
            disabled={!d.editable || d.busy}
            onChange={(e) => d.setOverall(e.target.value)}
          />
        </Field>
        {d.editable && (
          <div className="flex flex-wrap justify-end gap-3">
            <Button variant="secondary" disabled={d.busy} onClick={() => void d.saveDraft()}>
              Save as draft
            </Button>
            <Button variant="primary" disabled={d.busy} onClick={() => void d.submit()}>
              Submit self appraisal
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}
