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

export function useCan(
  key: string,
  level: PermissionLevel = "view",
  scope?: PermissionScope,
): boolean {
  const { user } = useAuth();
  return canGrant(user, key, level, scope);
}
