import { useState } from "react";
import { Button, Card, PageHeader, PageShell } from "../../../shared/ui";
import { apiClient } from "../../../app/api-client";
import { parseApiError } from "../../../shared/api/errors";
import { Can } from "../../../app/Can";

export function CompanyLifecyclePage() {
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function deactivate() {
    setBusy(true);
    setError(null);
    try {
      await apiClient.post("/companies/me/deactivate", { reason: reason.trim() || undefined });
      setDone(true);
      setConfirming(false);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <PageShell>
      <PageHeader
        title="Company lifecycle"
        description="Manage your company's active status."
      />
      {error && (
        <p role="alert" className="text-body text-danger bg-danger-bg border border-danger rounded-card px-4 py-3 m-0">
          {error}
        </p>
      )}
      {done && (
        <p role="status" className="text-body text-success bg-success-bg border border-success rounded-card px-4 py-3 m-0">
          Company deactivated.
        </p>
      )}
      {/* POST /companies/me/deactivate needs operate on company.lifecycle (company). */}
      <Can k="company.lifecycle" level="operate" scope="company">
      <Card title="Deactivate company" description="Only the company owner can deactivate the workspace.">
        {!confirming ? (
          <div>
            <Button variant="danger" onClick={() => setConfirming(true)}>
              Deactivate company
            </Button>
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            <input
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Reason for deactivation (optional)"
              className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary w-full"
            />
            <div className="flex gap-2">
              <Button variant="danger" onClick={deactivate} disabled={busy}>
                {busy ? "Deactivating…" : "Confirm deactivation"}
              </Button>
              <Button variant="secondary" onClick={() => setConfirming(false)} disabled={busy}>
                Cancel
              </Button>
            </div>
          </div>
        )}
      </Card>
      </Can>
    </PageShell>
  );
}
