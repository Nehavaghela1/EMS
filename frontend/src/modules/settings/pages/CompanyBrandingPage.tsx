import { useEffect, useState } from "react";
import { Button, Card, FormRow, PageHeader, PageShell } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { getMyCompany, updateMyCompany } from "../../identity/api";

export function CompanyBrandingPage() {
  const [logoUrl, setLogoUrl] = useState("");
  const [brandColor, setBrandColor] = useState("#2f5bea");
  const [subdomain, setSubdomain] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getMyCompany()
      .then((c) => {
        setLogoUrl((c as { logo_url?: string }).logo_url ?? "");
        setBrandColor((c as { brand_color?: string }).brand_color ?? "#2f5bea");
        setSubdomain((c as { subdomain?: string }).subdomain ?? "");
      })
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  async function save() {
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      await updateMyCompany({
        logo_url: logoUrl.trim() || null,
        brand_color: brandColor.trim() || null,
        subdomain: subdomain.trim() || null,
      } as Record<string, unknown>);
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
        title="Branding"
        description="Your company logo, brand colour, and workspace subdomain."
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
          Branding saved.
        </p>
      )}
      <Card title="Visual identity">
        <FormRow label="Logo URL" htmlFor="brand-logo">
          <input
            id="brand-logo"
            type="url"
            value={logoUrl}
            onChange={(e) => setLogoUrl(e.target.value)}
            placeholder="https://example.com/logo.png"
            className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-full"
          />
        </FormRow>
        <FormRow label="Brand colour" htmlFor="brand-color">
          <input
            id="brand-color"
            type="text"
            value={brandColor}
            onChange={(e) => setBrandColor(e.target.value)}
            placeholder="#2f5bea"
            className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-40"
          />
        </FormRow>
        <FormRow label="Subdomain" htmlFor="brand-subdomain" helpText="Used for your company's sign-in URL.">
          <input
            id="brand-subdomain"
            type="text"
            value={subdomain}
            onChange={(e) => setSubdomain(e.target.value)}
            placeholder="acme"
            className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-64"
          />
        </FormRow>
      </Card>
    </PageShell>
  );
}
