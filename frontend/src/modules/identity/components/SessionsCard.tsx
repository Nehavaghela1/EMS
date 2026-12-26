import { useEffect, useState } from "react";
import { useAuth } from "../../../app/auth-context";
import { parseApiError } from "../../../shared/api/errors";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { listSessions, signOutEverywhere, signOutSession, type SignedInSession } from "../sessions";

/** Where you are signed in (package 1.10): one row per device, with sign-out for each. */
export function SessionsCard() {
  const [sessions, setSessions] = useState<SignedInSession[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmAll, setConfirmAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const { logout } = useAuth();

  useEffect(() => {
    listSessions()
      .then(setSessions)
      .catch((err) => setError(parseApiError(err).message));
  }, []);

  async function signOut(id: string) {
    setError(null);
    try {
      await signOutSession(id);
      setSessions((current) => (current ?? []).filter((s) => s.id !== id));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  // "Sign out everywhere" (package 25 phase 3, finding 28): every device's session ends,
  // this one included, so the person lands on the sign-in page.
  async function signOutAll() {
    setBusy(true);
    setError(null);
    try {
      await signOutEverywhere();
    } catch (err) {
      setError(parseApiError(err).message);
      setBusy(false);
      setConfirmAll(false);
      return;
    }
    try {
      await logout();
    } catch {
      // The sessions are already ended on the server; this device is cleared regardless.
    }
  }

  return (
    <div className="card stack">
      <div className="row-between">
        <h2>Where you are signed in</h2>
        <button type="button" className="btn btn-outline btn-sm" onClick={() => setConfirmAll(true)}>
          Sign out everywhere
        </button>
      </div>
      <ConfirmDialog
        open={confirmAll}
        title="Sign out everywhere?"
        message="Every device signed in to your account is signed out, this one included. You will need to sign in again."
        confirmLabel="Sign out everywhere"
        danger
        busy={busy}
        onConfirm={() => void signOutAll()}
        onCancel={() => setConfirmAll(false)}
      />
      {error && <div className="alert alert-error">{error}</div>}
      {sessions && sessions.length === 0 && <p>No other sessions.</p>}
      {sessions && sessions.length > 0 && (
        <table className="table" aria-label="Sessions">
          <thead>
            <tr>
              <th>Device</th>
              <th>Signed in</th>
              <th>IP address</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => (
              <tr key={s.id}>
                <td>
                  {s.device_info || "Unknown device"}
                  {s.current && <strong> (this device)</strong>}
                </td>
                <td>{new Date(s.signed_in_at).toLocaleString()}</td>
                <td>{s.ip_address ?? "—"}</td>
                <td>
                  {!s.current && (
                    <button type="button" className="btn btn-link" onClick={() => void signOut(s.id)}>
                      Sign out
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
