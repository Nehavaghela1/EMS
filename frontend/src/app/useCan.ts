import { useAuth, type CurrentUser } from "./auth-context";

export type PermissionLevel = "none" | "view" | "operate" | "configure";
export type PermissionScope = "own" | "team" | "department" | "location" | "company";

const LEVEL_RANK: Record<PermissionLevel, number> = {
  none: 0,
  view: 1,
  operate: 2,
  configure: 3,
};

const SCOPE_RANK: Record<PermissionScope, number> = {
  own: 1,
  team: 2,
  department: 3,
  location: 4,
  company: 5,
};

export function canGrant(
  user: CurrentUser | null,
  key: string,
  level: PermissionLevel = "view",
  scope?: PermissionScope,
): boolean {
  if (!user) return false;
  if (user.role === "owner") return true;
  if (user.role === "super_admin") return false;
  const grant = user.grants?.[key];
  if (!grant) return false;
  const grantLevel = LEVEL_RANK[grant.level as PermissionLevel] ?? 0;
  if (grantLevel < LEVEL_RANK[level]) return false;
  if (scope !== undefined) {
    const grantScope = SCOPE_RANK[grant.scope as PermissionScope] ?? 0;
    if (grantScope < SCOPE_RANK[scope]) return false;
  }
  return true;
}

/**
 * How far the signed-in person's grant on `key` reaches, when it is at least `level`:
 * "own" up to "company". The owner reaches the whole company; no grant gives null.
 * Used where the same screen means different things at different reaches (a page
 * the server scopes is "Team attendance" to a manager, "Company attendance" to HR).
 */
export function grantScope(
  user: CurrentUser | null,
  key: string,
  level: PermissionLevel = "view",
): PermissionScope | null {
  if (!user || user.role === "super_admin") return null;
  if (user.role === "owner") return "company";
  const grant = user.grants?.[key];
  if (!grant) return null;
  if ((LEVEL_RANK[grant.level as PermissionLevel] ?? 0) < LEVEL_RANK[level]) return null;
  return grant.scope in SCOPE_RANK ? (grant.scope as PermissionScope) : null;
}

export function useCan(
  key: string,
  level: PermissionLevel = "view",
  scope?: PermissionScope,
): boolean {
  const { user } = useAuth();
  return canGrant(user, key, level, scope);
}
