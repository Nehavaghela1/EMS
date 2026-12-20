import { useState } from "react";
import { Button, Card, RadioGroup } from "../../../../shared/ui";
import type { AppraisalForm } from "../../api/cycleRun";
import { EditableSections, ReadOnlySections } from "./FormSections";
import { FIELD_CLASS, Field, FormMessages, StatusPill } from "./FormBits";
import { useFormDraft } from "./useFormDraft";

/** Screen 43 — feedback for one named employee (C2). The rater sees only this person,
 * their self-appraisal when the cycle allows it, and, when the admin allows anonymity,
 * chooses on submit whether to show their name (default: named, D3). */
export function MultiRaterForm({ form, onSaved }: { form: AppraisalForm; onSaved: (f: AppraisalForm) => void }) {
  const d = useFormDraft(form, onSaved);
  const [identity, setIdentity] = useState<"named" | "anonymous">(form.is_anonymous ? "anonymous" : "named");
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
      <div className="flex flex-col gap-6 lg:col-span-2">
        <Card
          title={`Feedback for ${form.employee_name}`}
          description={`${form.cycle_name}${form.deadline ? ` · due ${form.deadline}` : ""}`}
          actions={<StatusPill status={form.status} />}
        >
          <FormMessages form={form} error={d.error} notice={d.notice} />
          {form.status !== "not_started" && form.status !== "draft" && (
            <p className="m-0 text-body text-text-secondary">
              {form.is_anonymous ? "You submitted this anonymously." : "You submitted this with your name."}
            </p>
          )}
        </Card>
        <Card title="Your feedback">
          <EditableSections
            sections={form.sections}
            entries={d.entries}
            onChange={d.setEntries}
            ratingMax={form.rating_max}
            ratingStep={form.rating_step}
            minCommentLength={form.min_comment_length}
            disabled={!d.editable || d.busy}
          />
          <Field id="mr-overall" label="Overall comment">
            <textarea
              id="mr-overall"
              rows={3}
              className={FIELD_CLASS}
              value={d.overall}
              disabled={!d.editable || d.busy}
              onChange={(e) => d.setOverall(e.target.value)}
            />
          </Field>
          {d.editable && (
            <div className="flex flex-col gap-4">
              {form.anonymity_allowed && (
                <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
                <legend className="text-caption text-text-secondary">When you submit</legend>
                <RadioGroup
                  name="mr-identity"
                  value={identity}
                  onChange={(v) => setIdentity(v as "named" | "anonymous")}
                  options={[
                    { value: "named", label: "Show my name" },
                    {
                      value: "anonymous",
                      label: "Stay anonymous",
                      description: "Nobody, the admin included, can see who wrote it.",
                    },
                  ]}
                />
                </fieldset>
              )}
              <div className="flex flex-wrap justify-end gap-3">
                <Button variant="secondary" disabled={d.busy} onClick={() => void d.saveDraft()}>
                  Save as draft
                </Button>
                <Button
                  variant="primary"
                  disabled={d.busy}
                  onClick={() => void d.submit(form.anonymity_allowed && identity === "anonymous")}
                >
                  Share feedback
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
      <div className="flex flex-col gap-6">
        <Card title={`${form.employee_name}'s self appraisal`}>
          {form.self_appraisal ? (
            <ReadOnlySections sections={form.self_appraisal.sections} />
          ) : (
            <p className="m-0 text-body text-text-secondary">Not shared with raters in this cycle, or not submitted yet.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
