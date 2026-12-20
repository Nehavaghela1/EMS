import { useEffect, useState } from "react";
import { Button } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import type { SettingValue } from "../../identity/api";
import {
  getSettingImpact,
  setSettingValue,
  type EffectiveSetting,
  type EngineSetting,
  type EngineSettings,
} from "./api";
import { changedOn, sameValue, SCOPE_NAMES, valueLabel } from "./format";
import { HistoryDrawer } from "./HistoryDrawer";
import { OverridesDrawer } from "./OverridesDrawer";
import { SettingValueInput } from "./SettingValueInput";

export interface SettingRowProps {
  setting: EngineSetting;
  /** When a person is picked at the top of the box: what they get, from the server. */
  effective?: EffectiveSetting;
  personName?: string;
  selected: boolean;
  onSelect: (selected: boolean) => void;
  onSaved: (next: EngineSettings) => void;
  onOverridesChanged: (key: string, count: number) => void;
  highlighted?: boolean;
}

interface PendingSave {
  value: SettingValue | null;
  message: string;
}

/**
 * One setting (S3): label, plain description, current value, where it came from and
 * who changed it last; Overrides (only when overridable, S11), Reset naming the
 * default (S4), History (S14), and inactive with its reason (S68).
 */
export function SettingRow({
  setting,
  effective,
  personName,
  selected,
  onSelect,
  onSaved,
  onOverridesChanged,
  highlighted = false,
}: SettingRowProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<SettingValue>(setting.value);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState<PendingSave | null>(null);
  const [overridesOpen, setOverridesOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);

  useEffect(() => {
    if (!editing) setDraft(setting.value);
  }, [setting.value, editing]);

  useEffect(() => {
    if (!saved) return;
    const t = window.setTimeout(() => setSaved(false), 2500);
    return () => window.clearTimeout(t);
  }, [saved]);

  const canEdit = setting.editable && setting.is_active;
  const dirty = !sameValue(draft, setting.value);
  const isDefault = setting.source === "default";
  const consequence = setting.type === "choice" ? setting.consequence[String(editing ? draft : setting.value)] : undefined;
  const headingId = `setting-${setting.key.replace(/\./g, "-")}`;

  async function commit(value: SettingValue | null) {
    setBusy(true);
    setError(null);
    try {
      const next = await setSettingValue(setting.key, value);
      onSaved(next);
      setEditing(false);
      setSaved(true);
    } catch (e) {
      setError(parseApiError(e).message);
    } finally {
      setBusy(false);
      setPending(null);
    }
  }

  /** S13: a money setting names what changes and from when before it is saved. */
  async function requestSave(value: SettingValue | null) {
    if (!setting.affects_pay) {
      await commit(value);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const impact = await getSettingImpact(setting.key);
      const to = value === null ? setting.default : value;
      setPending({
        value,
        message: `${setting.label} changes from ${valueLabel(setting, setting.value)} to ${valueLabel(setting, to)}. ${impact.message}`,
      });
    } catch (e) {
      setError(parseApiError(e).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <article
      id={setting.key}
      aria-labelledby={headingId}
      className={`settings-engine-row flex flex-col gap-3 rounded-card border bg-surface p-4 transition-colors ${
        highlighted ? "border-accent ring-2 ring-accent/20" : "border-border"
      } ${setting.is_active ? "" : "opacity-75"}`}
    >
      <div className="flex flex-wrap items-start gap-3">
        {setting.editable && !isDefault && (
          <input
            type="checkbox"
            className="mt-1"
            checked={selected}
            onChange={(e) => onSelect(e.target.checked)}
            aria-label={`Select ${setting.label} for reset`}
          />
        )}
        <div className="min-w-0 flex-1">
          <h3 id={headingId} className="m-0 text-body font-semibold text-text-primary">
            {setting.label}
            {setting.affects_pay && (
              <span className="ml-2 rounded-full bg-warning-bg px-2 py-0.5 text-caption font-medium text-warning">
                Affects pay
              </span>
            )}
          </h3>
          <p className="m-0 mt-1 text-caption text-text-secondary">{setting.description}</p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1">
          {setting.overridable && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setOverridesOpen(true)}
              aria-label={`Overrides for ${setting.label} (${setting.override_count ?? 0})`}
            >
              Overrides
              <span
                className={`rounded-full px-1.5 text-caption ${
                  setting.override_count ? "bg-accent text-white" : "bg-surface-subtle text-text-muted"
                }`}
              >
                {setting.override_count ?? 0}
              </span>
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => setHistoryOpen(true)} aria-label={`History of ${setting.label}`}>
            History
          </Button>
        </div>
      </div>

      {!setting.is_active && setting.inactive_reason && (
        <p className="m-0 rounded-control bg-surface-subtle px-3 py-2 text-caption text-text-secondary" role="note">
          Not in use: {setting.inactive_reason}
        </p>
      )}

      {editing ? (
        <div className="flex flex-col gap-2">
          <SettingValueInput setting={setting} value={draft} onChange={setDraft} disabled={busy} />
          {consequence && <p className="m-0 text-caption text-text-secondary">{consequence}</p>}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" disabled={!dirty || busy} onClick={() => requestSave(draft)}>
              {busy ? "Saving…" : "Save"}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              data-esc-back
              disabled={busy}
              onClick={() => {
                setEditing(false);
                setDraft(setting.value);
                setError(null);
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="min-w-0">
            <p className="m-0 text-body font-medium text-text-primary">{valueLabel(setting, setting.value)}</p>
            {consequence && <p className="m-0 text-caption text-text-secondary">{consequence}</p>}
          </div>
          <span
            className={`rounded-full px-2 py-0.5 text-caption font-medium ${
              isDefault ? "bg-surface-subtle text-text-muted" : "bg-accent-bg text-accent"
            }`}
          >
            {isDefault ? "System default" : "Company value"}
          </span>
          {setting.last_changed_by && (
            <span className="text-caption text-text-muted">
              Changed by {setting.last_changed_by} · {changedOn(setting.last_changed_at)}
            </span>
          )}
          {saved && (
            <span role="status" className="text-caption font-medium text-success">
              Saved
            </span>
          )}
          <div className="ml-auto flex gap-1">
            {canEdit && (
              <Button size="sm" variant="secondary" onClick={() => setEditing(true)} aria-label={`Change ${setting.label}`}>
                Change
              </Button>
            )}
            {setting.editable && !isDefault && (
              <Button
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => requestSave(null)}
                title={`Puts it back to the system default: ${valueLabel(setting, setting.default)}`}
                aria-label={`Reset ${setting.label} to the default, ${valueLabel(setting, setting.default)}`}
              >
                Reset to {valueLabel(setting, setting.default)}
              </Button>
            )}
          </div>
        </div>
      )}

      {effective && personName && (
        <div className="rounded-control border border-accent/30 bg-accent-bg px-3 py-2" data-testid={`effective-${setting.key}`}>
          <p className="m-0 text-caption text-text-secondary">
            {personName} gets{" "}
            <strong className="text-text-primary">{valueLabel(setting, effective.value)}</strong>
            {effective.source === "override" && effective.scope_type && (
              <span className="ml-2 rounded-full bg-surface px-2 py-0.5 text-caption text-accent">
                {SCOPE_NAMES[effective.scope_type]} override
              </span>
            )}
          </p>
          <p className="m-0 text-caption text-text-muted">{effective.rule_explanation}</p>
        </div>
      )}

      {error && (
        <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
          {error}
        </p>
      )}

      <ConfirmDialog
        open={pending !== null}
        title={`Change ${setting.label}?`}
        message={pending?.message ?? ""}
        confirmLabel="Save change"
        busy={busy}
        onConfirm={() => pending && commit(pending.value)}
        onCancel={() => setPending(null)}
      />
      {overridesOpen && (
        <OverridesDrawer
          setting={setting}
          open={overridesOpen}
          onClose={() => setOverridesOpen(false)}
          onChanged={(count) => onOverridesChanged(setting.key, count)}
        />
      )}
      {historyOpen && <HistoryDrawer setting={setting} open={historyOpen} onClose={() => setHistoryOpen(false)} />}
    </article>
  );
}
