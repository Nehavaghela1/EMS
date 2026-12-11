import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { listSessions, signOutSession, type SignedInSession } from "../sessions";

/** Where you are signed in (package 1.10): one row per device, with sign-out for each. */
export function SessionsCard() {
  const [sessions, setSessions] = useState<SignedInSession[] | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  return (
    <div className="card stack">
      <h2>Where you are signed in</h2>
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
