import { useEffect, useMemo, useRef, useState } from "react";
import { Button, Drawer, EmptyState, Select } from "../../../shared/ui";
import { OverrideField } from "../../../shared/components/OverrideField";
import { parseApiError } from "../../../shared/api/errors";
import { listDepartments, listGroups } from "../../hr/api";
import { listLocations } from "../../identity/api";
import {
  addOverride,
  getOverrides,
  removeOverride,
  type EngineOverride,
  type EngineOverrides,
  type EngineSetting,
  type ScopeType,
} from "./api";
import { changedOn, SCOPE_NAMES, valueLabel } from "./format";
import { PersonPicker, type PickedPerson } from "./PersonPicker";
import { fromDraft, SettingValueInput, toDraft } from "./SettingValueInput";

const EMPLOYMENT_TYPES: { value: string; label: string }[] = [
  { value: "full_time", label: "Full time" },
  { value: "part_time", label: "Part time" },
  { value: "contract", label: "Contract" },
  { value: "intern", label: "Intern" },
  { value: "freelancer", label: "Freelancer" },
];

interface Option {
  value: string;
  label: string;
}

export interface OverridesDrawerProps {
  setting: EngineSetting;
  open: boolean;
  onClose: () => void;
  /** Called after every add or remove, with the new count, so the row's badge moves. */
  onChanged: (count: number) => void;
}

/** S8, S9: every override on one setting, and adding or removing one. */
export function OverridesDrawer({ setting, open, onClose, onChanged }: OverridesDrawerProps) {
  const [data, setData] = useState<EngineOverrides | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const [scopeType, setScopeType] = useState<ScopeType>(setting.override_scopes[0] ?? "department");
  const [scopeValue, setScopeValue] = useState("");
  const [person, setPerson] = useState<PickedPerson | null>(null);
  const [options, setOptions] = useState<Option[] | null>(null);
  const [draft, setDraft] = useState<string>("");
  const settingRef = useRef(setting);
  useEffect(() => {
    settingRef.current = setting;
  }, [setting]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    setError(null);
    getOverrides(setting.key)
      .then((d) => {
        if (!alive) return;
        setData(d);
        setDraft(toDraft(settingRef.current, d.company_value));
      })
      .catch((e) => alive && setError(parseApiError(e).message))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [open, setting.key]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setScopeValue("");
    setPerson(null);
    setOptions(null);
    const load = async (): Promise<Option[]> => {
      if (scopeType === "employment_type") return EMPLOYMENT_TYPES;
      if (scopeType === "department") {
        const page = await listDepartments({ limit: 100 });
        return page.items.map((d) => ({ value: d.id, label: d.name }));
      }
      if (scopeType === "location") {
        return (await listLocations()).map((l) => ({ value: l.id, label: l.name }));
      }
      if (scopeType === "group") {
        return (await listGroups()).map((g) => ({ value: g.id, label: g.name }));
      }
      return [];
    };
    if (scopeType !== "employee") {
      load()
        .then((o) => alive && setOptions(o))
        .catch(() => alive && setOptions([]));
    }
    return () => {
      alive = false;
    };
  }, [open, scopeType]);

  const chosen = scopeType === "employee" ? person?.id ?? "" : scopeValue;
  const existing = useMemo(
    () => data?.overrides.find((o) => o.scope_type === scopeType && o.scope_value === chosen) ?? null,
    [data, scopeType, chosen],
  );
  const company = data ? valueLabel(setting, data.company_value) : "";
  const draftValue = fromDraft(setting, draft);

  async function save(note: string) {
    if (!chosen) {
      setError(`Choose the ${SCOPE_NAMES[scopeType].toLowerCase()} first.`);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const next = await addOverride(setting.key, {
        scope_type: scopeType,
        scope_value: chosen,
        value: draftValue,
        note: note || null,
      });
      setData(next);
      onChanged(next.overrides.length);
      setScopeValue("");
      setPerson(null);
    } catch (e) {
      setError(parseApiError(e).message);
    } finally {
      setSaving(false);
    }
  }

  async function remove(o: EngineOverride) {
    setRemoving(o.id);
    setError(null);
    try {
      const next = await removeOverride(setting.key, o.id);
      setData(next);
      onChanged(next.overrides.length);
    } catch (e) {
      setError(parseApiError(e).message);
    } finally {
      setRemoving(null);
    }
  }

  function edit(o: EngineOverride) {
    setScopeType(o.scope_type);
    window.setTimeout(() => {
      if (o.scope_type === "employee") {
        const [name, code] = o.scope_label.split(" (");
        setPerson({ id: o.scope_value, name, code: (code ?? "").replace(/\)$/, "") });
      } else {
        setScopeValue(o.scope_value);
      }
      setDraft(toDraft(setting, o.value));
    }, 0);
  }

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={`Overrides: ${setting.label}`}
      description="Give a person, group, department, location or employment type a different value. Everyone else keeps the company value."
    >
      <div className="flex flex-col gap-6">
        {error && (
          <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
            {error}
          </p>
        )}

        <section aria-label="Current overrides" className="flex flex-col gap-2">
          <h3 className="m-0 text-label font-semibold text-text-primary">
            Current overrides{data ? ` (${data.overrides.length})` : ""}
          </h3>
          {loading && <p className="m-0 text-caption text-text-muted">Loading overrides…</p>}
          {!loading && data && data.overrides.length === 0 && (
            <EmptyState
              title="No overrides yet"
              description={`Everyone gets the company value: ${company}.`}
            />
          )}
          {!loading && data && data.overrides.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-2 p-0">
              {data.overrides.map((o) => (
                <li key={o.id} className="flex items-start gap-3 rounded-card border border-border bg-surface p-3">
                  <div className="min-w-0 flex-1">
                    <p className="m-0 text-body text-text-primary">
                      <span className="text-caption text-text-muted">{SCOPE_NAMES[o.scope_type]}: </span>
                      {o.scope_label}
                    </p>
                    <p className="m-0 text-body font-semibold text-text-primary">{valueLabel(setting, o.value)}</p>
                    {o.note && <p className="m-0 text-caption text-text-secondary">“{o.note}”</p>}
                    <p className="m-0 text-caption text-text-muted">
                      {o.set_by ? `Set by ${o.set_by}` : "Set"}
                      {o.set_at ? ` · ${changedOn(o.set_at)}` : ""}
                    </p>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    <Button size="sm" variant="ghost" onClick={() => edit(o)} aria-label={`Change override for ${o.scope_label}`}>
                      Change
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={removing === o.id}
                      onClick={() => remove(o)}
                      aria-label={`Remove override for ${o.scope_label}`}
                    >
                      {removing === o.id ? "Removing…" : "Remove"}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        {data && (
          <section aria-label="Add an override" className="flex flex-col gap-3 border-t border-border pt-4">
            <h3 className="m-0 text-label font-semibold text-text-primary">
              {existing ? "Change an override" : "Add an override"}
            </h3>
            <label className="flex flex-col gap-1 text-caption text-text-secondary">
              Applies to
              <Select
                aria-label="Applies to"
                value={scopeType}
                onChange={(e) => setScopeType(e.target.value as ScopeType)}
              >
                {setting.override_scopes.map((s) => (
                  <option key={s} value={s}>
                    {SCOPE_NAMES[s]}
                  </option>
                ))}
              </Select>
            </label>
            {scopeType === "employee" ? (
              <PersonPicker label="Person" value={person} onChange={setPerson} />
            ) : (
              <label className="flex flex-col gap-1 text-caption text-text-secondary">
                {SCOPE_NAMES[scopeType]}
                <Select
                  aria-label={SCOPE_NAMES[scopeType]}
                  value={scopeValue}
                  disabled={options === null}
                  onChange={(e) => setScopeValue(e.target.value)}
                >
                  <option value="">{options === null ? "Loading…" : `Choose a ${SCOPE_NAMES[scopeType].toLowerCase()}`}</option>
                  {(options ?? []).map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </Select>
                {options !== null && options.length === 0 && (
                  <span className="text-caption text-text-muted">
                    There are none yet. Add one first, then come back.
                  </span>
                )}
              </label>
            )}
            <OverrideField
              label={setting.label}
              scope="standing"
              systemLabel="Company value"
              systemValue={company}
              overrideValue={draft}
              finalValue={valueLabel(setting, draftValue)}
              comment={existing?.note ?? ""}
              commentRequired={false}
              saving={saving}
              saveLabel={existing ? "Save change" : "Add override"}
              onSave={({ comment }) => save(comment)}
              renderInput={({ value, onChange, disabled }) => (
                <SettingValueInput
                  setting={setting}
                  value={fromDraft(setting, value)}
                  onChange={(next) => {
                    const text = toDraft(setting, next);
                    onChange(text);
                    setDraft(text);
                  }}
                  disabled={disabled}
                  ariaLabel="Override value"
                />
              )}
            />
          </section>
        )}
      </div>
    </Drawer>
  );
}
