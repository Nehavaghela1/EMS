import type { ReactNode } from "react";
import { useCan, type PermissionLevel, type PermissionScope } from "./useCan";

/**
 * Render guard for one control: `children` appear only when the signed-in person's
 * grant on `k` reaches `level` (and `scope`, when given). Otherwise `fallback`, which
 * defaults to nothing, so the control is absent from the DOM rather than disabled.
 *
 * A control the backend would refuse is never drawn. There is deliberately no
 * `disabled` option.
 */
export function Can({
  k,
  level,
  scope,
  fallback = null,
  children,
}: {
  k: string;
  level: PermissionLevel;
  scope?: PermissionScope;
  fallback?: ReactNode;
  children: ReactNode;
}) {
  return <>{useCan(k, level, scope) ? children : fallback}</>;
}
