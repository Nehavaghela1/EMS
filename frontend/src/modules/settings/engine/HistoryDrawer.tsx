import { useEffect, useState } from "react";
import { Drawer, EmptyState } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import type { SettingValue } from "../../identity/api";
import { getSettingHistory, type EngineSetting, type HistoryEntry } from "./api";
import { changedOn, SCOPE_NAMES, valueLabel } from "./format";

const ACTION_NAMES: Record<string, string> = {
  SETTINGS_UPDATED: "Changed",
  SETTING_RESET: "Reset to default",
  SETTINGS_RESET: "Reset to default",
  SETTINGS_IMPORTED: "Imported",
  SETTING_OVERRIDE_SET: "Override set",
  SETTING_OVERRIDE_REMOVED: "Override removed",
  SETTING_OVERRIDES_SET: "Overrides saved",
};

export interface HistoryDrawerProps {
  setting: EngineSetting;
  open: boolean;
  onClose: () => void;
}

/** S14: the last changes to one setting, read from the audit log. */
export function HistoryDrawer({ setting, open, onClose }: HistoryDrawerProps) {
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setEntries(null);
    setError(null);
    getSettingHistory(setting.key)
      .then((e) => alive && setEntries(e))
      .catch((e) => alive && setError(parseApiError(e).message));
    return () => {
      alive = false;
    };
  }, [open, setting.key]);

  const show = (v: SettingValue | null) => (v === null ? "—" : valueLabel(setting, v));

  return (
    <Drawer open={open} onClose={onClose} title={`History: ${setting.label}`} description="Every change, newest first, from the audit log.">
      {error && (
        <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
          {error}
        </p>
      )}
      {!error && entries === null && <p className="m-0 text-caption text-text-muted">Loading history…</p>}
      {entries !== null && entries.length === 0 && (
        <EmptyState title="Never changed" description="This setting has kept its value since the company was set up." />
      )}
      {entries !== null && entries.length > 0 && (
        <ol className="m-0 flex list-none flex-col gap-3 p-0" aria-label="Changes">
          {entries.map((e, i) => (
            <li key={`${e.at}-${i}`} className="rounded-card border border-border bg-surface p-3">
              <p className="m-0 text-label font-semibold text-text-primary">
                {ACTION_NAMES[e.action] ?? e.action}
                <span className="font-normal text-text-muted">
                  {" · "}
                  {e.scope_type === "company" ? "Company value" : `${SCOPE_NAMES[e.scope_type] ?? e.scope_type}: ${e.scope_label ?? ""}`}
                </span>
              </p>
              {(e.old_value !== null || e.new_value !== null) && (
                <p className="m-0 text-body text-text-secondary">
                  {show(e.old_value)} <span aria-hidden="true">→</span>
                  <span className="sr-only"> to </span> <strong className="text-text-primary">{show(e.new_value)}</strong>
                </p>
              )}
              <p className="m-0 text-caption text-text-muted">
                {e.actor ?? "Someone"} · {changedOn(e.at)}
              </p>
            </li>
          ))}
        </ol>
      )}
    </Drawer>
  );
}
