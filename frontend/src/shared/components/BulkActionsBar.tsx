import { useCallback, useState } from "react";
import { useAuth } from "../../app/auth-context";
import { canGrant, type PermissionLevel, type PermissionScope } from "../../app/useCan";
import { Button } from "../ui";
import { parseApiError } from "../api/errors";
import { ConfirmDialog } from "./ConfirmDialog";
import type { ListSelection } from "./useListView";

/**
 * Package 20 (O32): the one bulk actions bar, above the grid whenever rows are
 * selected. It shows how many rows are selected, offers "Select all" for the rows the
 * current filter shows (never more), and only the actions the person's grants allow
 * (Rule 14). An action acts on the selected rows the filter still shows, and its
 * confirmation names that exact count: select all of 50 filtered rows out of 5,000 and
 * it says 50.
 */

export interface BulkAction<T> {
  id: string;
  label: string;
  /** The grant the action needs; drawn only when the person holds it. */
  permission?: { key: string; level: PermissionLevel; scope?: PermissionScope };
  danger?: boolean;
  /** Ask before acting. The question is given the real count. */
  confirm?: (count: number) => string;
  /** Most rows one run may take (a server cap); more and the action is disabled. */
  max?: number;
  run: (rows: T[]) => Promise<unknown> | unknown;
}

export interface BulkActionsBarProps<T> {
  list: ListSelection<T>;
  actions: BulkAction<T>[];
  /** The thing a row is, for the count: "employee" → "3 employees selected". */
  noun?: { one: string; many: string };
}

export function countLabel(count: number, noun: { one: string; many: string }): string {
  return `${count} ${count === 1 ? noun.one : noun.many}`;
}

export function BulkActionsBar<T>({ list, actions, noun = { one: "row", many: "rows" } }: BulkActionsBarProps<T>) {
  const { user } = useAuth();
  const [pending, setPending] = useState<BulkAction<T> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Stable: the dialog re-runs its focus effect whenever onCancel changes identity.
  const cancel = useCallback(() => setPending(null), []);

  const allowed = actions.filter(
    (a) => !a.permission || canGrant(user, a.permission.key, a.permission.level, a.permission.scope),
  );
  const { count, allSelected, rows: selectedRows } = list.selection;
  if (count === 0) return null;

  async function act(action: BulkAction<T>) {
    setBusy(true);
    setError(null);
    try {
      await action.run(selectedRows);
      list.selection.clear();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
      setPending(null);
    }
  }

  return (
    <div
      role="region"
      aria-label="Bulk actions"
      className="flex flex-wrap items-center gap-2 mb-3 px-3 py-2 rounded-card border border-accent bg-accent-bg"
    >
      <span className="text-sm font-semibold text-accent" role="status">
        {countLabel(count, noun)} selected
      </span>
      {!allSelected && (
        <Button size="sm" variant="ghost" onClick={list.selection.selectAll}>
          Select all {countLabel(list.rows.length, noun)}
        </Button>
      )}
      <Button size="sm" variant="ghost" onClick={list.selection.clear}>
        Clear selection
      </Button>
      <div className="flex flex-wrap items-center gap-2 ml-auto">
        {allowed.map((a) => {
          const tooMany = a.max !== undefined && count > a.max;
          return (
            <Button
              key={a.id}
              size="sm"
              variant={a.danger ? "danger" : "secondary"}
              disabled={busy || tooMany}
              title={tooMany ? `At most ${a.max} at a time` : undefined}
              onClick={() => (a.confirm ? setPending(a) : void act(a))}
            >
              {a.label}
            </Button>
          );
        })}
      </div>
      {error && (
        <p role="alert" className="w-full text-sm text-danger m-0">
          {error}
        </p>
      )}
      {allowed.some((a) => a.max !== undefined && count > a.max) && (
        <p className="w-full text-xs text-text-muted m-0">
          Some actions take at most {Math.min(...allowed.filter((a) => a.max !== undefined).map((a) => a.max as number))} rows at a time.
        </p>
      )}
      <ConfirmDialog
        open={pending !== null}
        title={pending?.label ?? ""}
        message={pending?.confirm?.(count) ?? ""}
        confirmLabel={pending ? `${pending.label} (${count})` : "Confirm"}
        danger={pending?.danger}
        busy={busy}
        onConfirm={() => pending && void act(pending)}
        onCancel={cancel}
      />
    </div>
  );
}
