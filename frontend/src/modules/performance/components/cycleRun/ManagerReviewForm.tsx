import { Button, Card } from "../../../../shared/ui";
import type { AppraisalForm, FormView } from "../../api/cycleRun";
import { EditableSections, ReadOnlySections } from "./FormSections";
import { FIELD_CLASS, Field, FormMessages, ScoreLine, StatusPill, statusText } from "./FormBits";
import { useFormDraft } from "./useFormDraft";

const FORM_LABEL: Record<string, string> = { self: "Self appraisal", multi_rater: "Multi-rater", manager: "Reviewer" };

function OtherForm({ title, view }: { title: string; view: FormView }) {
  return (
    <details className="rounded-card border border-border p-4">
      <summary className="cursor-pointer text-body font-medium text-text-primary">
        {title} · {statusText(view.status)}
        {view.score_hidden ? "" : view.score !== null ? ` · score ${view.score}` : ""}
      </summary>
      <div className="mt-3 flex flex-col gap-3">
        <ReadOnlySections sections={view.sections} />
        {view.overall_comment && <p className="m-0 text-body text-text-secondary">{view.overall_comment}</p>}
      </div>
    </details>
  );
}

/** Screen 33 — the manager's review (C3). The form on the left; beside it the
 * self-appraisal (unless the cycle hides it until published), the multi-rater input
 * (anonymous ones carry no name: the server never sends it), earlier levels' reviews and
 * the running Summary, every score computed by the server. */
export function ManagerReviewForm({ form, onSaved }: { form: AppraisalForm; onSaved: (f: AppraisalForm) => void }) {
  const d = useFormDraft(form, onSaved);
  const submitLabel = form.approval_required ? "Submit for approval" : "Submit review";
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-5">
      <div className="flex flex-col gap-6 xl:col-span-3">
        <Card
          title={`Review of ${form.employee_name}`}
          description={`${form.cycle_name} · level ${form.level_order}${form.is_final_level ? " (final)" : ""}${
            form.deadline ? ` · due ${form.deadline}` : ""
          }`}
          actions={<StatusPill status={form.status} />}
        >
          <FormMessages form={form} error={d.error} notice={d.notice} />
          <ScoreLine score={form.score} hidden={form.score_hidden} label="Score of this review" />
        </Card>
        <Card title="Your review">
          <EditableSections
            sections={form.sections}
            entries={d.entries}
            onChange={d.setEntries}
            ratingMax={form.rating_max}
            ratingStep={form.rating_step}
            minCommentLength={form.min_comment_length}
            disabled={!d.editable || d.busy}
          />
          <Field id="mgr-overall" label="Overall comment">
            <textarea
              id="mgr-overall"
              rows={3}
              className={FIELD_CLASS}
              value={d.overall}
              disabled={!d.editable || d.busy}
              onChange={(e) => d.setOverall(e.target.value)}
            />
          </Field>
          {form.may_override_band && (
            <Field id="mgr-final-band" label="Final rating">
              <select
                id="mgr-final-band"
                className={FIELD_CLASS}
                value={d.finalBand}
                disabled={!d.editable || d.busy}
                onChange={(e) => d.setFinalBand(e.target.value)}
              >
                <option value="">Calculated from the score</option>
                {form.band_names.map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {form.is_final_level && form.form_type === "manager" && !form.may_override_band && (
            <p className="m-0 text-caption text-text-secondary">
              The final rating is calculated from the score and locked for this cycle.
            </p>
          )}
          {d.editable && (
            <div className="flex flex-wrap justify-end gap-3">
              <Button variant="secondary" disabled={d.busy} onClick={() => void d.saveDraft()}>
                Save as draft
              </Button>
              <Button variant="primary" disabled={d.busy} onClick={() => void d.submit()}>
                {submitLabel}
              </Button>
            </div>
          )}
        </Card>
      </div>
      <aside className="flex flex-col gap-6 xl:col-span-2" aria-label="What others said">
        <Card title="Summary">
          {form.summary === null || form.summary.score_hidden ? (
            <p className="m-0 text-body text-text-secondary">Scores are hidden from reviewers in this cycle.</p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {form.summary.modules.map((m, i) => (
                <li key={`${m.form_type}-${m.level_order}-${i}`} className="text-body text-text-primary">
                  {FORM_LABEL[m.form_type]}
                  {m.form_type === "manager" ? ` level ${m.level_order}` : ""}: {m.score ?? "no score"}
                </li>
              ))}
              {form.summary.current_score != null && (
                <li className="text-body font-semibold text-text-primary">
                  This review: {form.summary.current_score}
                  {form.summary.current_band ? ` (${form.summary.current_band})` : ""}
                </li>
              )}
              {form.summary.modules.length === 0 && form.summary.current_score == null && (
                <li className="text-body text-text-secondary">Nothing submitted yet.</li>
              )}
            </ul>
          )}
        </Card>
        <Card title="Self appraisal">
          {form.self_appraisal ? (
            <OtherForm title={`By ${form.employee_name}`} view={form.self_appraisal} />
          ) : (
            <p className="m-0 text-body text-text-secondary">
              {form.self_appraisal_hidden_reason ?? "Not submitted yet."}
            </p>
          )}
        </Card>
        <Card title="Multi-rater feedback">
          {form.multi_rater_inputs.length === 0 ? (
            <p className="m-0 text-body text-text-secondary">No feedback in yet.</p>
          ) : (
            form.multi_rater_inputs.map((v) => (
              <OtherForm key={v.id} title={v.is_anonymous ? "Anonymous" : v.author_name ?? "Rater"} view={v} />
            ))
          )}
        </Card>
        {form.earlier_levels.length > 0 && (
          <Card title="Earlier reviewers">
            {form.earlier_levels.map((v) => (
              <OtherForm key={v.id} title={`Level ${v.level_order}: ${v.author_name ?? "Reviewer"}`} view={v} />
            ))}
          </Card>
        )}
      </aside>
    </div>
  );
}
