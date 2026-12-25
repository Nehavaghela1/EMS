import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DataTable, FormRow, Select, type DataTableColumn } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { formatDateTime } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { boxPath } from "../../settings/engine/boxes";
import {
  createInviteTemplate,
  deleteInviteTemplate,
  listCandidates,
  listInviteTemplates,
  makeInviteTemplateDefault,
  previewInviteTemplate,
  updateInviteTemplate,
  type InviteTemplate,
  type MergeField,
  type PreviewOut,
} from "../api";
import { OnboardingNav } from "../components/OnboardingNav";

/**
 * Package 21 (O15 to O18): the invite email templates, edited here in Onboarding. Several
 * named templates, one default; the merge fields come from the server; a preview renders
 * the exact message a real candidate would get. Which template a department, location or
 * employment type gets is the settings engine's override on `onboarding.invite_template`
 * (O17), linked from here rather than rebuilt.
 */

const TEMPLATE_SETTING = "onboarding.invite_template";
const OVERRIDE_LINK = `${boxPath("onboarding", "pre_joining")}#${TEMPLATE_SETTING}`;

interface Draft {
  id: string | null;
  name: string;
  subject: string;
  body: string;
}

function TemplateEditor({
  draft,
  fields,
  onSaved,
  onCancel,
}: {
  draft: Draft;
  fields: MergeField[];
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState<Draft>(draft);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [candidateId, setCandidateId] = useState("");
  const [preview, setPreview] = useState<PreviewOut | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const candidates = useQuery({ queryKey: ["onboarding", "candidates", "for-preview"], queryFn: () => listCandidates() });

  async function save() {
    setError(null);
    if (!form.name.trim() || !form.subject.trim() || !form.body.trim()) {
      setError("Name, subject and body are all required.");
      return;
    }
    setBusy(true);
    try {
      const input = { name: form.name.trim(), subject: form.subject.trim(), body: form.body.trim() };
      if (form.id) await updateInviteTemplate(form.id, input);
      else await createInviteTemplate(input);
      onSaved();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function runPreview() {
    setPreviewError(null);
    setPreview(null);
    try {
      setPreview(await previewInviteTemplate({ candidate_id: candidateId, subject: form.subject, body: form.body }));
    } catch (err) {
      setPreviewError(parseApiError(err).message);
    }
  }

  return (
    <Card title={form.id ? `Edit ${draft.name}` : "New invite template"}>
      <FormRow label="Name" htmlFor="tpl-name" required>
        <input id="tpl-name" className="input" value={form.name} maxLength={100} onChange={(e) => setForm({ ...form, name: e.target.value })} />
      </FormRow>
      <FormRow label="Subject" htmlFor="tpl-subject" required>
        <input id="tpl-subject" className="input" value={form.subject} maxLength={255} onChange={(e) => setForm({ ...form, subject: e.target.value })} />
      </FormRow>
      <FormRow label="Body" htmlFor="tpl-body" required helpText="A merge field the server cannot fill is left empty, never shown as written.">
        <textarea id="tpl-body" className="input" rows={10} value={form.body} maxLength={20000} onChange={(e) => setForm({ ...form, body: e.target.value })} />
      </FormRow>
      <div>
        <p className="m-0 text-label">Merge fields (click to add to the body)</p>
        <ul aria-label="Merge fields" className="flex flex-wrap gap-2 m-0 p-0 list-none">
          {fields.map((f) => (
            <li key={f.name}>
              <Button size="sm" variant="ghost" title={f.description} onClick={() => setForm({ ...form, body: `${form.body}{{ ${f.name} }}` })}>
                {`{{ ${f.name} }}`}
              </Button>
              <span className="text-caption text-text-muted"> {f.description}</span>
            </li>
          ))}
        </ul>
      </div>
      {error && (
        <p role="alert" className="m-0 text-caption text-danger">
          {error}
        </p>
      )}
      <div className="flex gap-2 justify-end">
        <Button variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button variant="primary" onClick={() => void save()} disabled={busy}>
          {busy ? "Saving…" : "Save template"}
        </Button>
      </div>

      <div className="flex flex-col gap-2 border-t border-border pt-3">
        <p className="m-0 text-label">Preview with a real candidate</p>
        <div className="flex gap-2 items-center">
          <Select aria-label="Candidate for preview" value={candidateId} onChange={(e) => setCandidateId(e.target.value)} className="w-64">
            <option value="">Choose a candidate</option>
            {(candidates.data ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.full_name}
              </option>
            ))}
          </Select>
          <Button size="sm" disabled={!candidateId || !form.subject.trim() || !form.body.trim()} onClick={() => void runPreview()}>
            Preview
          </Button>
        </div>
        {previewError && (
          <p role="alert" className="m-0 text-caption text-danger">
            {previewError}
          </p>
        )}
        {preview && (
          <section aria-label="Preview" className="rounded-card border border-border p-3">
            <p className="m-0 text-caption">To: {preview.to}</p>
            <p className="m-0 font-semibold">{preview.subject}</p>
            <pre className="m-0 whitespace-pre-wrap font-sans">{preview.body}</pre>
          </section>
        )}
      </div>
    </Card>
  );
}

export function InviteTemplatesPage() {
  const queryClient = useQueryClient();
  const canConfigure = useCan("hr.onboarding_setup", "configure", "company");
  const templates = useQuery({ queryKey: ["onboarding", "invite-templates"], queryFn: listInviteTemplates });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<InviteTemplate | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["onboarding", "invite-templates"] });
  }

  async function act(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await refresh();
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  const columns: DataTableColumn<InviteTemplate>[] = [
    { key: "name", header: "Name", render: (t) => (t.is_default ? `${t.name} (default)` : t.name) },
    { key: "subject", header: "Subject", render: (t) => t.subject },
    { key: "updated", header: "Last changed", render: (t) => formatDateTime(t.updated_at) },
    {
      key: "actions",
      header: "",
      render: (t) =>
        canConfigure ? (
          <div className="flex gap-2">
            <Button size="sm" onClick={() => setDraft({ id: t.id, name: t.name, subject: t.subject, body: t.body })}>
              Edit
            </Button>
            {!t.is_default && (
              <Button size="sm" variant="ghost" onClick={() => void act(() => makeInviteTemplateDefault(t.id))}>
                Make default
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => setDeleting(t)}>
              Delete
            </Button>
          </div>
        ) : null,
    },
  ];

  const data = templates.data;
  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      <Card
        title="Invite email templates"
        description={
          data && !data.templates.some((t) => t.is_default)
            ? "No template is marked default, so candidates get the built-in wording."
            : undefined
        }
        actions={
          canConfigure && !draft ? (
            <>
              <Link to={OVERRIDE_LINK} className="text-label">
                Template by department, location or employment type
              </Link>
              <Button
                size="sm"
                variant="primary"
                onClick={() => setDraft({ id: null, name: "", subject: data?.builtin_subject ?? "", body: data?.builtin_body ?? "" })}
              >
                New template
              </Button>
            </>
          ) : null
        }
      >
        {error && (
          <p role="alert" className="m-0 text-caption text-danger">
            {error}
          </p>
        )}
        {templates.isError ? (
          <p role="alert">{parseApiError(templates.error).message}</p>
        ) : templates.isLoading ? (
          <p aria-busy="true">Loading templates…</p>
        ) : (
          <DataTable columns={columns} rows={data?.templates ?? []} rowKey={(t) => t.id} emptyTitle="No templates yet" />
        )}
      </Card>
      {draft && data && (
        <TemplateEditor
          key={draft.id ?? "new"}
          draft={draft}
          fields={data.fields}
          onCancel={() => setDraft(null)}
          onSaved={() => {
            setDraft(null);
            void refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={deleting !== null}
        title="Delete template"
        message={`Delete the template "${deleting?.name ?? ""}"? It can no longer be chosen for an invite.`}
        confirmLabel="Delete"
        danger
        onConfirm={() => {
          const target = deleting;
          setDeleting(null);
          if (target) void act(() => deleteInviteTemplate(target.id));
        }}
        onCancel={() => setDeleting(null)}
      />
    </div>
  );
}
