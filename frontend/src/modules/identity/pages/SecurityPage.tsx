import { useEffect, useState, type FormEvent } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { CodeField, MfaSecretPanel, RecoveryCodesPanel } from "../components/MfaParts";
import { SessionsCard } from "../components/SessionsCard";
import {
  confirmMfa,
  disableMfa,
  getMfaStatus,
  replaceRecoveryCodes,
  startMfa,
  type MfaSecret,
  type MfaStatus,
} from "../mfa";

/**
 * Sign-in security (package 1.11): turn two-step sign-in on or off, and replace the
 * recovery codes. Whether it is required is the company's setting
 * (`security.mfa_policy`, Company settings, owner only); when required it cannot be
 * turned off here.
 */
export function SecurityPage() {
  const [status, setStatus] = useState<MfaStatus | null>(null);
  const [secret, setSecret] = useState<MfaSecret | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [action, setAction] = useState<"off" | "codes" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function reload() {
    try {
      setStatus(await getMfaStatus());
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  useEffect(() => {
    void reload();
  }, []);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  function begin() {
    void run(async () => {
      setSecret(await startMfa());
      setCode("");
    });
  }

  function confirm(e: FormEvent) {
    e.preventDefault();
    void run(async () => {
      setCodes(await confirmMfa(code));
      setSecret(null);
      setCode("");
      await reload();
    });
  }

  function submitAction(e: FormEvent) {
    e.preventDefault();
    void run(async () => {
      if (action === "off") {
        await disableMfa({ code });
      } else {
        setCodes(await replaceRecoveryCodes(code));
      }
      setAction(null);
      setCode("");
      await reload();
    });
  }

  return (
    <div className="stack">
      <PageHeader title="Sign-in security" />
      {error && <div className="alert alert-error">{error}</div>}

      {codes && <RecoveryCodesPanel codes={codes} doneLabel="I have saved them" onDone={() => setCodes(null)} />}

      {status && !codes && (
        <div className="card stack">
          <h2>Two-step sign-in</h2>
          <p>
            {status.enabled
              ? `On since ${new Date(status.enabled_at ?? "").toLocaleDateString()}. ${status.recovery_codes_left} recovery codes left.`
              : "Off. Turn it on to be asked for a code from an authenticator app after your password."}
          </p>
          {status.required && <p className="text-sm">Your company requires two-step sign-in.</p>}

          {!status.enabled && !secret && (
            <button type="button" className="btn btn-primary" onClick={begin} disabled={busy}>
              Turn on
            </button>
          )}

          {secret && (
            <form className="stack" onSubmit={confirm}>
              <MfaSecretPanel secret={secret} />
              <CodeField id="mfa_confirm_code" label="Code from the app" value={code} onChange={setCode} />
              <button type="submit" className="btn btn-primary" disabled={busy || code.length !== 6}>
                Confirm and turn on
              </button>
            </form>
          )}

          {status.enabled && !action && (
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn" onClick={() => setAction("codes")}>
                New recovery codes
              </button>
              {!status.required && (
                <button type="button" className="btn btn-danger" onClick={() => setAction("off")}>
                  Turn off
                </button>
              )}
            </div>
          )}

          {action && (
            <form className="stack" onSubmit={submitAction}>
              <CodeField id="mfa_action_code" label="Code from the app" value={code} onChange={setCode} />
              <div className="row" style={{ gap: 8 }}>
                <button type="submit" className="btn btn-primary" disabled={busy || code.length !== 6}>
                  {action === "off" ? "Turn off two-step sign-in" : "Make new recovery codes"}
                </button>
                <button type="button" className="btn" onClick={() => setAction(null)}>
                  Cancel
                </button>
              </div>
            </form>
          )}
        </div>
      )}

      <SessionsCard />
    </div>
  );
}
