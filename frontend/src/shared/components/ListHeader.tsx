import { useState, type ReactNode } from "react";
import { useAuth } from "../../app/auth-context";
import { grantScope, useCan, type PermissionLevel } from "../../app/useCan";
import type { NavScope } from "../../app/moduleNav";
import { Button } from "../ui";
import { exportSavedView } from "../api/savedViews";
import { parseApiError } from "../api/errors";
import { SavedViews } from "./SavedViews";
import { rowScopesFor, ROW_SCOPE_LABELS } from "./listHeaderRules";
import type { ListViewControl } from "./useListView";

/**
 * Package 20: the one header every list screen draws above its table (O26 to O28, O31).
 * Left to right, in the same place on every screen: the named view selector with its
 * Edit link and the unsaved-changes marker; the row scope (My data · My team · All
 * data), only the scopes the person's grant reaches; then Export (the view as on
 * screen) and the screen's own actions. A screen never assembles its own.
 */

export interface RowScopeControl {
  value: NavScope;
  onChange: (scope: NavScope) => void;
  /** The grant whose reach decides which scopes are offered. */
  permission: { key: string; level?: PermissionLevel };
  /** The scopes this screen's server call supports; all three when left out. */
  supported?: readonly NavScope[];
}

export interface ListHeaderProps {
  list: ListViewControl;
  /** Row scope selector, for a list whose server call takes a scope (Rule 14). */
  scope?: RowScopeControl;
  /** The screen's own buttons ("New project"), drawn at the right. */
  actions?: ReactNode;
  /** Hide Export where a list must never leave the screen. */
  noExport?: boolean;
}

export function ListHeader({ list, scope, actions, noExport = false }: ListHeaderProps) {
  const { user } = useAuth();
  const canExport = useCan("platform.list_export", "operate");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "error" | "done"; text: string } | null>(null);

  const reach = scope ? grantScope(user, scope.permission.key, scope.permission.level ?? "view") : null;
  const scopes = scope ? rowScopesFor(reach, scope.supported) : [];

  async function runExport() {
    setBusy(true);
    setMessage(null);
    try {
      const data = await list.exportData();
      await exportSavedView({ entity: list.entity, view_id: list.saved?.id ?? null, columns: data.columns, rows: data.rows });
      setMessage({ kind: "done", text: `Exported ${data.rows.length} ${data.rows.length === 1 ? "row" : "rows"}.` });
    } catch (err) {
      setMessage({ kind: "error", text: parseApiError(err).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3 mb-3" data-testid="list-header" role="toolbar" aria-label="List view">
      <SavedViews list={list} />
      {scope && scopes.length > 1 && (
        <div role="radiogroup" aria-label="Rows" className="flex items-center gap-1">
          {scopes.map((s) => (
            <Button
              key={s}
              size="sm"
              variant={scope.value === s ? "primary" : "secondary"}
              role="radio"
              aria-checked={scope.value === s}
              onClick={() => scope.onChange(s)}
            >
              {ROW_SCOPE_LABELS[s]}
            </Button>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2 ml-auto">
        {message && (
          <span role={message.kind === "error" ? "alert" : "status"} className={`text-sm ${message.kind === "error" ? "text-danger" : "text-text-muted"}`}>
            {message.text}
          </span>
        )}
        {canExport && !noExport && (
          <Button size="sm" variant="secondary" onClick={runExport} disabled={busy}>
            {busy ? "Exporting…" : "Export"}
          </Button>
        )}
        {actions}
      </div>
    </div>
  );
}
