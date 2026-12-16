import { useEffect, useState } from "react";
import { Button, Card, FormRow, PageHeader, PageShell, RadioGroup, Toggle } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { getCompanySettings, updateCompanySettings } from "../../identity/api";

const PRIVACY_KEYS = [
  "privacy.birthday",
  "privacy.work_anniversary",
  "privacy.mobile_number",
  "privacy.search_by_mobile",
] as const;

export function CompanyPrivacyPage() {
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getCompanySettings()
      .then((res) => {
        const next: Record<string, unknown> = {};
        for (const s of res.settings) {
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

  return (
    <PageShell>
      <PageHeader
        title="Privacy"
        description="Control what personal details employees can see about each other."
        actions={
          <Button variant="primary" onClick={save} disabled={saving}>
            {saving ? "Saving…" : "Save"}
          </Button>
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
      <Card title="Directory and celebrations visibility">
        <FormRow label="Birthday visibility">
          <RadioGroup
            name="privacy.birthday"
            options={[
              { value: "everyone", label: "Everyone in the company" },
              { value: "team", label: "Team only" },
              { value: "nobody", label: "Nobody" },
            ]}
            value={String(values["privacy.birthday"] ?? "everyone")}
            onChange={(v) => setValues((p) => ({ ...p, "privacy.birthday": v }))}
          />
        </FormRow>
        <FormRow label="Work anniversary visibility">
          <RadioGroup
            name="privacy.work_anniversary"
            options={[
              { value: "everyone", label: "Everyone in the company" },
              { value: "team", label: "Team only" },
              { value: "nobody", label: "Nobody" },
            ]}
            value={String(values["privacy.work_anniversary"] ?? "everyone")}
            onChange={(v) => setValues((p) => ({ ...p, "privacy.work_anniversary": v }))}
          />
        </FormRow>
        <FormRow label="Mobile number visibility">
          <RadioGroup
            name="privacy.mobile_number"
            options={[
              { value: "everyone", label: "Everyone in the company" },
              { value: "hr_only", label: "HR and managers only" },
            ]}
            value={String(values["privacy.mobile_number"] ?? "everyone")}
            onChange={(v) => setValues((p) => ({ ...p, "privacy.mobile_number": v }))}
          />
        </FormRow>
        <FormRow label="Search by mobile">
          <Toggle
            checked={Boolean(values["privacy.search_by_mobile"] ?? true)}
            onChange={(checked) => setValues((p) => ({ ...p, "privacy.search_by_mobile": checked }))}
            label="Allow finding employees by mobile number"
          />
        </FormRow>
      </Card>
    </PageShell>
  );
}
