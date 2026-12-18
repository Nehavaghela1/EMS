import { useEffect, useState } from "react";
import { Button, Card, FormRow, PageHeader, PageShell, RadioGroup, Toggle } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { getCompanySettings, updateCompanySettings } from "../../identity/api";
import { useCan } from "../../../app/useCan";

const PRIVACY_KEYS = [
  "privacy.birthday",
  "privacy.work_anniversary",
  "privacy.mobile_number",
  "privacy.search_by_mobile",
] as const;

const AUDIENCE = [
  { value: "everyone", label: "Everyone in the company" },
  { value: "team", label: "Team only" },
  { value: "nobody", label: "Nobody" },
];
const MOBILE = [
  { value: "everyone", label: "Everyone in the company" },
  { value: "hr_only", label: "HR and managers only" },
];

function labelOf(options: { value: string; label: string }[], value: string): string {
  return options.find((o) => o.value === value)?.label ?? value;
}

export function CompanyPrivacyPage() {
  // The privacy.* settings are catalogued under hr.employees: seeing them needs view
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
          if ((PRIVACY_KEYS as readonly string[]).includes(s.key)) {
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

  const birthday = String(values["privacy.birthday"] ?? "everyone");
  const anniversary = String(values["privacy.work_anniversary"] ?? "everyone");
  const mobile = String(values["privacy.mobile_number"] ?? "everyone");
  const searchByMobile = Boolean(values["privacy.search_by_mobile"] ?? true);

  return (
    <PageShell>
      <PageHeader
        title="Privacy"
        description="Control what personal details employees can see about each other."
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
          Privacy settings saved.
        </p>
      )}
      {canView && (
        <Card title="Directory and celebrations visibility">
          <FormRow label="Birthday visibility">
            {canEdit ? (
              <RadioGroup
                name="privacy.birthday"
                options={AUDIENCE}
                value={birthday}
                onChange={(v) => setValues((p) => ({ ...p, "privacy.birthday": v }))}
              />
            ) : (
              <span>{labelOf(AUDIENCE, birthday)}</span>
            )}
          </FormRow>
          <FormRow label="Work anniversary visibility">
            {canEdit ? (
              <RadioGroup
                name="privacy.work_anniversary"
                options={AUDIENCE}
                value={anniversary}
                onChange={(v) => setValues((p) => ({ ...p, "privacy.work_anniversary": v }))}
              />
            ) : (
              <span>{labelOf(AUDIENCE, anniversary)}</span>
            )}
          </FormRow>
          <FormRow label="Mobile number visibility">
            {canEdit ? (
              <RadioGroup
                name="privacy.mobile_number"
                options={MOBILE}
                value={mobile}
                onChange={(v) => setValues((p) => ({ ...p, "privacy.mobile_number": v }))}
              />
            ) : (
              <span>{labelOf(MOBILE, mobile)}</span>
            )}
          </FormRow>
          <FormRow label="Search by mobile">
            {canEdit ? (
              <Toggle
                checked={searchByMobile}
                onChange={(checked) => setValues((p) => ({ ...p, "privacy.search_by_mobile": checked }))}
                label="Allow finding employees by mobile number"
              />
            ) : (
              <span>{searchByMobile ? "Allowed" : "Not allowed"}</span>
            )}
          </FormRow>
        </Card>
      )}
    </PageShell>
  );
}
