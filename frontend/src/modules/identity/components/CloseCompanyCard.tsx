import { useState } from "react";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { parseApiError } from "../../../shared/api/errors";
import { PasswordInput } from "../../../shared/components/PasswordInput";
import { deactivateMyCompany } from "../api";

/**
 * The owner closes their own company (package 25 phase 3, finding 28). Admin persona:
 * it sits under Settings > Company profile and shows only to someone holding
 * `company.lifecycle` at operate (by default the owner alone). The password is asked
 * again; afterwards every user of the company, the owner included, is signed out.
 * Reopening is done by the platform (super admin), which the text says plainly.
 */
export function CloseCompanyCard() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!canGrant(user, "company.lifecycle", "operate", "company")) return null;

  async function close(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await deactivateMyCompany(reason.trim(), password);
    } catch (err) {
      setError(parseApiError(err).message);
      setBusy(false);
      return;
    }
    try {
      await logout();
    } catch {
      // The company is already closed on the server; this device is cleared regardless.
    }
  }

  return (
    <section className="card stack" aria-labelledby="close-company-title">
      <h2 id="close-company-title">Close this company</h2>
      <p className="text-sm text-muted">
        Closing stops everyone in the company from signing in, you included. Data is kept. To reopen
        the company, contact the platform team.
      </p>
      {!open ? (
        <div>
          <button type="button" className="btn btn-outline" onClick={() => setOpen(true)}>
            Close company…
          </button>
        </div>
      ) : (
        <form className="stack" onSubmit={(e) => void close(e)} aria-label="Close company">
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          <div className="field">
            <label htmlFor="close-company-reason">Reason</label>
            <textarea
              id="close-company-reason"
              value={reason}
              maxLength={500}
              required
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          <PasswordInput
            id="close-company-password"
            label="Your password"
            value={password}
            required
            autoComplete="current-password"
            onChange={setPassword}
          />
          <div className="row-end">
            <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)} disabled={busy}>
              Cancel
            </button>
            <button
              type="submit"
              className="btn btn-danger"
              disabled={busy || !reason.trim() || !password}
            >
              {busy ? "Closing…" : "Close company"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
