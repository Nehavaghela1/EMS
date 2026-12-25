import { useCallback, useEffect, useState } from "react";
import { Button, Card, Drawer, FormRow } from "../../../shared/ui";
import { useAuth } from "../../../app/auth-context";
import { useCan } from "../../../app/useCan";
import { useToast } from "../../../app/toast-context";
import { parseApiError } from "../../../shared/api/errors";
import { getStatutoryConfig, updateStatutoryConfig, type StatutoryConfig } from "../api";

const FIELD = "w-full rounded-control border border-border-strong bg-surface px-3 py-2 text-body text-text-primary";

/**
 * The company payout account that Create Payment Batch pays from (P51). Moved here from
 * the old single-screen pay run's "Setup Payout" banner, which was the only place to set
 * it: same fields, same PUT /payroll/statutory-config call. The account number comes back
 * masked; sending the masked value back unchanged keeps the stored number (the server
 * checks for it). Saving needs configure on payroll.statutory_config (company).
 */
export function PayoutAccountCard({ onSaved }: { onSaved?: () => void }) {
  const { user } = useAuth();
  const { notify } = useToast();
  const canConfigure = useCan("payroll.statutory_config", "configure", "company");
  // WP34: the bank-branch code (India: IFSC) only where the country has one.
  const branchLabel = user?.locale ? user.locale.branch_code_label ?? null : "Branch code";
  const [config, setConfig] = useState<StatutoryConfig | null>(null);
  const [open, setOpen] = useState(false);
  // WP34: start empty; the saved account (if any) is loaded below. Never a sample account.
  const [bankName, setBankName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [branchCode, setBranchCode] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setConfig(await getStatutoryConfig());
    } catch {
      setConfig(null);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function openForm() {
    setBankName(config?.payout_bank_name ?? "");
    setAccountNumber(config?.payout_account_number ?? "");
    setBranchCode(config?.payout_ifsc_code ?? "");
    setOpen(true);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      await updateStatutoryConfig({
        payout_bank_name: bankName,
        payout_account_number: accountNumber,
        payout_ifsc_code: branchLabel ? branchCode : null,
        payout_enabled: true,
      });
      setOpen(false);
      notify("Payout account saved.", "success");
      await load();
      onSaved?.();
    } catch (err) {
      notify(parseApiError(err).message || "Failed to save payout configuration", "error");
    } finally {
      setSaving(false);
    }
  }

  const hasAccount = Boolean(config?.payout_account_number);

  return (
    <Card title="Company payout account">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="m-0 text-body text-text-primary" data-testid="payout-account">
          {hasAccount
            ? `${config?.payout_bank_name ?? ""} · ${config?.payout_account_number}`
            : "No payout account set up yet."}
        </p>
        {canConfigure && (
          <Button variant="secondary" onClick={openForm}>
            {hasAccount ? "Change payout account" : "Set up payout account"}
          </Button>
        )}
      </div>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        title="Company payout account"
        footer={
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setOpen(false)} disabled={saving}>
              Cancel
            </Button>
            <Button variant="primary" type="submit" form="payout-account-form" disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        }
      >
        <form id="payout-account-form" onSubmit={(e) => void save(e)} className="flex flex-col gap-4">
          <p className="m-0 text-body text-text-secondary">
            The account number is encrypted when saved and shown masked afterwards.
          </p>
          <FormRow label="Bank" htmlFor="payout-bank">
            <input id="payout-bank" className={FIELD} value={bankName} onChange={(e) => setBankName(e.target.value)} placeholder="Bank name" required />
          </FormRow>
          <FormRow label="Account number" htmlFor="payout-account-number">
            <input
              id="payout-account-number"
              className={FIELD}
              value={accountNumber}
              onChange={(e) => setAccountNumber(e.target.value)}
              placeholder={branchLabel ? "Account number" : "IBAN"}
              required
            />
          </FormRow>
          {branchLabel && (
            <FormRow label={branchLabel} htmlFor="payout-branch">
              <input
                id="payout-branch"
                className={`${FIELD} uppercase`}
                value={branchCode}
                onChange={(e) => setBranchCode(e.target.value.toUpperCase())}
                required
              />
            </FormRow>
          )}
        </form>
      </Drawer>
    </Card>
  );
}
