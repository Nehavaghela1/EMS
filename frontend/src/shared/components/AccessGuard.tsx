import type { ReactNode } from "react";
import { useAuth } from "../../app/auth-context";
import { allows, type RouteRule } from "../../app/routeAccess";
import { AccessDenied } from "./AccessDenied";

/** Wraps a screen: someone who may not open it sees the access message where the
 * screen would be. Must be inside `RequireAuth`, which handles the signed-out case. */
export function AccessGuard({ rule, children }: { rule: RouteRule; children: ReactNode }) {
  const { user } = useAuth();
  if (!user) return null;
  return allows(user, rule) ? <>{children}</> : <AccessDenied />;
}
