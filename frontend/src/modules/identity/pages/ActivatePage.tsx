import { useState, useEffect, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { landingPathForRole } from "../../../app/role-landing";
import { parseApiError, fieldErrorsFromDetails } from "../../../shared/api/errors";
import { PasswordInput } from "../../../shared/components/PasswordInput";
import { activateAccount, checkUsernameAvailable, previewActivation } from "../api";
import { MfaChallengeStep } from "../components/MfaParts";
import { challengeFrom, type MfaChallenge } from "../mfa";
import { activateAccountSchema } from "../schemas";

/** Page 3 (Spec 14.3, public). Route 10 previews the invite; route 11
 * activates and logs the caller straight in (Spec 10.2's own note: "no
 * second login step") — so success here goes directly to the landing
 * page via `establishSession`, never back through `/login`. */
export function ActivatePage() {
  const { token } = useParams<{ token: string }>();
  const navigate = useNavigate();
  const { establishSession } = useAuth();

  // Active Session Override: clear cached session / auth tokens prior to activation
  // to avoid cross-user session pollution in the same browser
  useEffect(() => {
    try {
      localStorage.clear();
      sessionStorage.clear();
    } catch {
      // Ignore storage errors
    }
  }, []);

  const previewQuery = useQuery({
    queryKey: ["activation-preview", token],
    queryFn: () => previewActivation(token as string),
    enabled: Boolean(token),
    retry: false,
  });

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Tell the person a username is taken when they leave the field, not after submit
  // (package 25 phase 3). A failed check stays silent: submit still decides.
  async function checkUsername() {
    const wanted = username.trim();
    if (!token || !wanted) return;
    try {
      const available = await checkUsernameAvailable(wanted, token);
      setFieldErrors((current) => {
        const { username: _drop, ...rest } = current;
        return available ? rest : { ...rest, username: "This username is already taken. Choose another." };
      });
    } catch {
      // network or token problem: the submit reports it
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!token) return;
    setFormError(null);
    setFieldErrors({});

    const parsed = activateAccountSchema.safeParse({ username, password });
    if (!parsed.success) {
      const errors: Record<string, string> = {};
      for (const issue of parsed.error.issues) {
        const key = issue.path[0];
        if (typeof key === "string") errors[key] = issue.message;
      }
      setFieldErrors(errors);
      return;
    }

    setSubmitting(true);
    try {
      const result = await activateAccount({ token, username: username.trim(), password });
      const next = challengeFrom(result);
      if (next || !result.access_token) {
        setChallenge(next);
        return;
      }
      await establishSession(result.access_token);
      navigate(landingPathForRole("employee"), { replace: true });
    } catch (err) {
      const parsedErr = parseApiError(err);
      setFormError(parsedErr.message);
      if (parsedErr.code === "conflict") {
        setFieldErrors({ username: parsedErr.message });
      } else {
        const fromServer = fieldErrorsFromDetails(parsedErr.details);
        if (Object.keys(fromServer).length > 0) setFieldErrors(fromServer);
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
            navigate(landingPathForRole("employee"), { replace: true });
          }}
        />
      </div>
    );
  }

  if (previewQuery.isLoading) {
    return (
      <div className="center-screen">
        <div className="spinner" />
      </div>
    );
  }

  if (previewQuery.isError) {
    // Route 10 returns 404 for an unknown, expired, or already-redeemed
    // token — the backend's own message ("Invitation not found or has
    // expired.") is already the clear, non-raw state this page needs.
    return (
      <div className="center-screen">
        <div className="card stack auth-card">
          <h1>Invitation no longer valid</h1>
          <p className="subtitle">
            {parseApiError(previewQuery.error).message} Ask your HR admin to resend the
            invitation.
          </p>
        </div>
      </div>
    );
  }

  const preview = previewQuery.data;
  if (!preview) return null;

  return (
    <div className="center-screen">
      <form className="card stack auth-card" onSubmit={handleSubmit}>
        <div>
          <h1>
            Welcome, {preview.first_name}
            {preview.last_name ? ` ${preview.last_name}` : ""}
          </h1>
          <p className="subtitle">
            Finish setting up your account at <strong>{preview.company_name}</strong>. This
            invitation expires {new Date(preview.expires_at).toLocaleString()}.
          </p>
        </div>

        {formError && !fieldErrors.username && <div className="alert alert-error">{formError}</div>}

        <div className={"field" + (fieldErrors.username ? " has-error" : "")}>
          <label htmlFor="username">Choose a username</label>
          <input
            id="username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            onBlur={() => void checkUsername()}
          />
          {fieldErrors.username && <span className="field-error">{fieldErrors.username}</span>}
        </div>

        <PasswordInput
          id="password"
          label="Choose a password"
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
          error={fieldErrors.password}
        />

        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? "Activating…" : "Activate account"}
        </button>
      </form>
    </div>
  );
}
