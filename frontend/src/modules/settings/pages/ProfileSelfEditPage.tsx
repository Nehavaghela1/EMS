import { useEffect, useState } from "react";
import { Button, Card, FormRow, PageHeader, PageShell, RadioGroup, Toggle } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { getCompanySettings, updateCompanySettings } from "../../identity/api";
import { useCan } from "../../../app/useCan";

const PROFILE_KEYS = [
  "profile.self_edit_contacts",
  "profile.max_personal_emails",
  "profile.max_phones",
  "profile.self_editable_fields",
  "profile.photo_updated_by",
  "profile.photo_needs_approval",
] as const;

const CONTACTS = [
  { value: "direct", label: "They can edit it" },
  { value: "approval", label: "They can ask — it needs approval" },
  { value: "locked", label: "They cannot change it" },
];
const PHOTO = [
  { value: "employee", label: "Employee and HR" },
  { value: "hr_only", label: "HR only" },
];

function labelOf(options: { value: string; label: string }[], value: string): string {
  return options.find((o) => o.value === value)?.label ?? value;
}

export function ProfileSelfEditPage() {
  // The profile.* settings are catalogued under hr.employees: seeing them needs view
  // (own scope), changing them needs configure at company scope (settings catalogue).
  const canView = useCan("hr.employees", "view", "own");
  const canEdit = useCan("hr.employees", "configure", "company");
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getCompanySettings()
      .then((res) => {
        const next: Record<string, unknown> = {};
        for (const s of res) {
          if ((PROFILE_KEYS as readonly string[]).includes(s.key)) {
            next[s.key] = s.value;
          }
        }
        setValues(next);
      })
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function save() {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      await updateCompanySettings(values as Record<string, never>);
      setSaved(true);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  const contacts = String(values["profile.self_edit_contacts"] ?? "direct");
  const maxEmails = Number(values["profile.max_personal_emails"] ?? 2);
  const maxPhones = Number(values["profile.max_phones"] ?? 2);
  const photoBy = String(values["profile.photo_updated_by"] ?? "employee");
  const photoApproval = Boolean(values["profile.photo_needs_approval"] ?? false);
  const fields = Array.isArray(values["profile.self_editable_fields"])
    ? (values["profile.self_editable_fields"] as string[]).join(", ")
    : "";

  return (
    <PageShell>
      <PageHeader
        title="What employees may edit"
        description="Control which profile fields and contact details employees can update themselves."
        actions={
          canEdit ? (
            <Button variant="primary" onClick={save} disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
          ) : undefined
        }
      />
      {error && (
        <p role="alert" className="text-body text-danger bg-danger-bg border border-danger rounded-card px-4 py-3 m-0">
          {error}
        </p>
      )}
      {saved && (
        <p role="status" className="text-body text-success bg-success-bg border border-success rounded-card px-4 py-3 m-0">
          Profile edit settings saved.
        </p>
      )}
      {canView && (
        <Card title="Contacts and photo">
          <FormRow label="Contact self-editing">
            {canEdit ? (
              <RadioGroup
                name="profile.self_edit_contacts"
                options={CONTACTS}
                value={contacts}
                onChange={(v) => setValues((p) => ({ ...p, "profile.self_edit_contacts": v }))}
              />
            ) : (
              <span>{labelOf(CONTACTS, contacts)}</span>
            )}
          </FormRow>
          <FormRow label="Max personal emails" htmlFor="profile-max-emails">
            {canEdit ? (
              <input
                id="profile-max-emails"
                type="number"
                min={1}
                max={5}
                value={maxEmails}
                onChange={(e) => setValues((p) => ({ ...p, "profile.max_personal_emails": Number(e.target.value) }))}
                className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-24"
              />
            ) : (
              <span id="profile-max-emails">{maxEmails}</span>
            )}
          </FormRow>
          <FormRow label="Max phone numbers" htmlFor="profile-max-phones">
            {canEdit ? (
              <input
                id="profile-max-phones"
                type="number"
                min={1}
                max={5}
                value={maxPhones}
                onChange={(e) => setValues((p) => ({ ...p, "profile.max_phones": Number(e.target.value) }))}
                className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-24"
              />
            ) : (
              <span id="profile-max-phones">{maxPhones}</span>
            )}
          </FormRow>
          <FormRow label="Who may change photo">
            {canEdit ? (
              <RadioGroup
                name="profile.photo_updated_by"
                options={PHOTO}
                value={photoBy}
                onChange={(v) => setValues((p) => ({ ...p, "profile.photo_updated_by": v }))}
              />
            ) : (
              <span>{labelOf(PHOTO, photoBy)}</span>
            )}
          </FormRow>
          <FormRow label="Photo needs approval">
            {canEdit ? (
              <Toggle
                checked={photoApproval}
                onChange={(checked) => setValues((p) => ({ ...p, "profile.photo_needs_approval": checked }))}
                label="Require HR approval for profile photo changes"
              />
            ) : (
              <span>{photoApproval ? "Yes" : "No"}</span>
            )}
          </FormRow>
          <FormRow label="Self-editable fields" helpText="Comma-separated field keys for profile.self_editable_fields.">
            {canEdit ? (
              <input
                type="text"
                value={fields}
                onChange={(e) =>
                  setValues((p) => ({
                    ...p,
                    "profile.self_editable_fields": e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  }))
                }
                className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-full"
              />
            ) : (
              <span>{fields || "—"}</span>
            )}
          </FormRow>
        </Card>
      )}
    </PageShell>
  );
}
