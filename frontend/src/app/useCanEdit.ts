import { useAuth } from "./auth-context";
import { canGrant, type PermissionScope } from "./useCan";

export type KeyAccess = { canView: boolean; canOperate: boolean; canConfigure: boolean };

/**
 * The three levels of one permission key in a single hook call, so a page with many
 * controls asks once: `const { canView, canOperate, canConfigure } = useCanEdit("hr.letters")`.
 * `scope`, when given, applies to all three answers.
 */
export function useCanEdit(key: string, scope?: PermissionScope): KeyAccess {
  const { user } = useAuth();
  return {
    canView: canGrant(user, key, "view", scope),
    canOperate: canGrant(user, key, "operate", scope),
    canConfigure: canGrant(user, key, "configure", scope),
  };
}
