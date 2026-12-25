import type { NavScope } from "../../app/moduleNav";
import type { PermissionScope } from "../../app/useCan";

/** O28: the row-scope words, the same three scopes as the navigation (package 17). */
export const ROW_SCOPE_LABELS: Record<NavScope, string> = {
  my: "My data",
  team: "My team",
  org: "All data",
};

const ORDER: NavScope[] = ["my", "team", "org"];

/** The row scopes a grant reaches: own → My data; team, department or location → also
 * My team; company → also All data. No grant → none. Never a scope the person cannot
 * use (Rule 14), and only the ones the screen's server call supports. */
export function rowScopesFor(reach: PermissionScope | null, supported?: readonly NavScope[]): NavScope[] {
  if (reach === null) return [];
  const allowed = new Set<NavScope>(["my"]);
  if (reach !== "own") allowed.add("team");
  if (reach === "company") allowed.add("org");
  return ORDER.filter((s) => allowed.has(s) && (supported === undefined || supported.includes(s)));
}
