import { useEffect, useState, type FormEvent } from "react";
import { parseApiError } from "../../../shared/api/errors";
import {
  confirmMfaAtLogin,
  startMfaAtLogin,
  verifyMfa,
  type MfaChallenge,
  type MfaSecret,
} from "../mfa";

/** The secret to put into an authenticator app: as a link (opens the app on a phone)
 * or typed in by hand, grouped in fours so it is easy to read. */
export function MfaSecretPanel({ secret }: { secret: MfaSecret }) {
  return (
    <div className="stack">
      <p className="text-sm">
        Add this account to an authenticator app (Google Authenticator, Microsoft Authenticator,
        1Password and similar). On a phone, <a href={secret.otpauth_uri}>open it in the app</a>; otherwise
        type in this key:
      </p>
      <code data-testid="mfa-secret" style={{ fontSize: "1.1em", letterSpacing: "0.05em" }}>
        {secret.secret.match(/.{1,4}/g)?.join(" ")}
      </code>
    </div>
  );
}

/** Recovery codes, shown once. */
export function RecoveryCodesPanel({ codes, onDone, doneLabel }: { codes: string[]; onDone: () => void; doneLabel: string }) {
  return (
    <div className="stack">
      <div className="alert alert-warning">
        Save these recovery codes somewhere safe. Each one signs you in once if you lose your phone.
        They will not be shown again.
      </div>
      <ul aria-label="Recovery codes" style={{ fontFamily: "monospace", columns: 2 }}>
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
      <button type="button" className="btn btn-primary" onClick={onDone}>
        {doneLabel}
      </button>
    </div>
  );
}

export function CodeField({ id, label, value, onChange }: { id: string; label: string; value: string; onChange: (v: string) => void }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        inputMode="numeric"
        autoComplete="one-time-code"
        maxLength={6}
        value={value}
        onChange={(e) => onChange(e.target.value.replace(/\D/g, ""))}
      />
    </div>
  );
}

/**
 * The second step of a sign-in: either the code from the app (or a recovery code), or,
 * when the company requires two-step sign-in and it is not set up yet, setting it up now.
 * Calls `onSignedIn` with the access token once done.
 */
export function MfaChallengeStep({ challenge, onSignedIn }: { challenge: MfaChallenge; onSignedIn: (accessToken: string) => Promise<void> }) {
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [secret, setSecret] = useState<MfaSecret | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (challenge.kind !== "setup") return;
    startMfaAtLogin(challenge.token)
      .then(setSecret)
      .catch((err) => setError(parseApiError(err).message));
  }, [challenge]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (challenge.kind === "verify") {
        const factor = useRecovery ? { recovery_code: recovery.trim() } : { code };
        const result = await verifyMfa(challenge.token, factor);
        await onSignedIn(result.access_token);
      } else {
        const result = await confirmMfaAtLogin(challenge.token, code);
        setToken(result.access_token);
        setCodes(result.recovery_codes);
      }
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  if (codes && token) {
    return (
      <div className="card stack auth-card">
        <h1>Two-step sign-in is on</h1>
        <RecoveryCodesPanel codes={codes} doneLabel="Continue" onDone={() => void onSignedIn(token)} />
      </div>
    );
  }

  return (
    <form className="card stack auth-card" onSubmit={submit}>
      <div>
        <h1>{challenge.kind === "verify" ? "Two-step sign-in" : "Set up two-step sign-in"}</h1>
        <p className="subtitle">
          {challenge.kind === "verify"
            ? "Enter the six-digit code from your authenticator app."
            : "Your company requires a code from an authenticator app at every sign-in."}
        </p>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {challenge.kind === "setup" && secret && <MfaSecretPanel secret={secret} />}
      {useRecovery ? (
        <div className="field">
          <label htmlFor="recovery_code">Recovery code</label>
          <input id="recovery_code" autoComplete="off" value={recovery} onChange={(e) => setRecovery(e.target.value)} />
        </div>
      ) : (
        <CodeField id="mfa_code" label="Six-digit code" value={code} onChange={setCode} />
      )}
      <button className="btn btn-primary" type="submit" disabled={busy || (challenge.kind === "setup" && !secret)}>
        {challenge.kind === "verify" ? "Verify" : "Turn on and sign in"}
      </button>
      {challenge.kind === "verify" && (
        <button type="button" className="btn btn-link" onClick={() => setUseRecovery((v) => !v)}>
          {useRecovery ? "Use the code from the app" : "Use a recovery code instead"}
        </button>
      )}
    </form>
  );
}
