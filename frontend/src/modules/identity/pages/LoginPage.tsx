import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { parseApiError, type ParsedApiError } from "../../../shared/api/errors";
import { PasswordInput } from "../../../shared/components/PasswordInput";
import { MfaChallengeStep } from "../components/MfaParts";
import type { MfaChallenge } from "../mfa";

interface LocationState {
  from?: string;
  passwordReset?: boolean;
}

/** Part 3: a locked-out user should be told when the lock clears, not just
 * that it's locked (Spec 9.4 already returns `locked_until` — this is the
 * one place in the app that formats it for a human instead of showing the
 * server's raw ISO timestamp verbatim). Every other error still surfaces
 * the server's own message unchanged. */
function formatLoginError(error: ParsedApiError): string {
  if (error.code === "account_locked" && typeof error.details?.locked_until === "string") {
    const until = new Date(error.details.locked_until).toLocaleTimeString([], {
      hour: "numeric",
      minute: "2-digit",
    });
    return `Too many failed attempts. Try again after ${until}, or reset your password below.`;
  }
  return error.message;
}

export function LoginPage() {
  const { login, establishSession, sessionExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const locationState = location.state as LocationState | null;

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [companyCode, setCompanyCode] = useState("");
  const [companies, setCompanies] = useState<string[] | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);

  function goOn() {
    navigate(locationState?.from ?? "/dashboard", { replace: true });
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const next = await login(email, password, companyCode || undefined);
      if (next) {
        setChallenge(next);
        return;
      }
      goOn();
    } catch (err) {
      const parsed = parseApiError(err);
      setError(parsed);
      if (parsed.code === "company_required") {
        const list = parsed.details?.companies;
        setCompanies(Array.isArray(list) ? (list as string[]) : []);
      } else {
        setCompanies(null);
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (challenge) {
    return (
      <div className="center-screen">
        <MfaChallengeStep
          challenge={challenge}
          onSignedIn={async (accessToken) => {
            await establishSession(accessToken);
            goOn();
          }}
        />
      </div>
    );
  }

  return (
    <div className="center-screen">
      <form className="card stack auth-card" onSubmit={handleSubmit}>
        <div>
          <h1>EMS</h1>
          <p className="subtitle">Sign in to your account</p>
        </div>

        {!error && locationState?.passwordReset && (
          <div className="alert alert-success">Password reset. Sign in with your new password.</div>
        )}
        {!error && !locationState?.passwordReset && sessionExpired && (
          <div className="alert alert-error">Your session expired. Sign in again to continue.</div>
        )}
        {error && error.code === "company_pending_approval" && (
          <div className="alert alert-warning" style={{ background: "#fffbeb", borderColor: "#fef3c7", color: "#92400e" }}>
            <strong>⏳ Pending Review:</strong> {formatLoginError(error)}
          </div>
        )}
        {error && error.code !== "company_pending_approval" && (
          <div className="alert alert-error">{formatLoginError(error)}</div>
        )}

        <div className="field">
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>

        <PasswordInput
          id="password"
          label="Password"
          value={password}
          onChange={setPassword}
          autoComplete="current-password"
          required
        />

        {companies && (
          <div className="field">
            <label htmlFor="company_code">
              Select or enter the company code to sign in:
            </label>
            <div style={{ display: "flex", flexDirection: "column", gap: "8px", margin: "6px 0 10px 0" }}>
              {companies.map((c: any) => {
                const name = typeof c === "string" ? c : c.name;
                const code = typeof c === "string" ? c : c.code;
                return (
                  <button
                    key={code || name}
                    type="button"
                    onClick={() => {
                      if (code) setCompanyCode(code);
                    }}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "8px 12px",
                      background: companyCode === code ? "var(--color-primary-light, #eff6ff)" : "#f8fafc",
                      border: companyCode === code ? "2px solid var(--color-primary, #2563eb)" : "1px solid #e2e8f0",
                      borderRadius: "6px",
                      cursor: "pointer",
                      textAlign: "left",
                      fontSize: "13px",
                    }}
                  >
                    <span style={{ fontWeight: 600, color: "#1e293b" }}>🏢 {name}</span>
                    {code && (
                      <span style={{ fontFamily: "monospace", background: "#e2e8f0", padding: "2px 6px", borderRadius: "4px", fontSize: "11px", fontWeight: 700, color: "#334155" }}>
                        {code}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            <input
              id="company_code"
              type="text"
              placeholder="e.g. NEHARO-5746 or ANKITS-2296"
              required
              value={companyCode}
              onChange={(e) => setCompanyCode(e.target.value)}
            />
          </div>
        )}

        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? "Signing in…" : "Sign in"}
        </button>

        <div className="row-between text-sm">
          <Link to="/register-company">Register your company</Link>
          <Link to="/forgot-password">Forgot password?</Link>
        </div>
      </form>
    </div>
  );
}
