import { Link } from "react-router-dom";
import { FORBIDDEN_MESSAGE } from "../../app/forbidden-events";
import { useAuth } from "../../app/auth-context";
import { landingPathForRole } from "../../app/role-landing";

/** The one message for a screen or an action this person may not use. */
export const ACCESS_DENIED_MESSAGE = FORBIDDEN_MESSAGE;

/** Shown in place of a screen the person cannot open, never a silent redirect: a
 * link that lands somewhere else with no word looks like a broken product. */
export function AccessDenied() {
  const { user } = useAuth();
  return (
    <div className="card stack" role="alert" style={{ maxWidth: 480, margin: "48px auto", textAlign: "center", gap: "12px" }}>
      <h1 style={{ margin: 0, fontSize: "1.25rem" }}>{ACCESS_DENIED_MESSAGE}</h1>
      <p className="text-muted" style={{ margin: 0 }}>
        Your role does not include this page. If you need it, ask your company owner or HR administrator.
      </p>
      {user && (
        <Link className="btn btn-primary" to={landingPathForRole(user.role)}>
          Go to my home page
        </Link>
      )}
    </div>
  );
}
