import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, EmptyState } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { SettingsLayout } from "../layout/SettingsLayout";
import {
  getEffectiveSettings,
  getEngineSettings,
  resetSettings,
  SETTINGS_QUERY_KEY,
  type EffectiveSetting,
  type EngineSettings,
} from "../engine/api";
import { BOX_ICONS, boxPath } from "../engine/boxes";
import { valueLabel } from "../engine/format";
import { PersonPicker, type PickedPerson } from "../engine/PersonPicker";
import { SettingRow } from "../engine/SettingRow";

/**
 * One box of the settings grid (package 11). Its pages are the sub-navigation; each
 * setting is a row (S3). Picking a person at the top switches every row to what that
 * person actually gets and the rule that produced it, resolved by the server (S10).
 */
export function SettingsBoxPage() {
  const { boxId = "", pageId } = useParams();
  const { hash } = useLocation();
  const queryClient = useQueryClient();
  const all = useQuery({ queryKey: SETTINGS_QUERY_KEY, queryFn: () => getEngineSettings() });
  const [person, setPerson] = useState<PickedPerson | null>(null);
  const [effective, setEffective] = useState<Record<string, EffectiveSetting> | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [changedOnly, setChangedOnly] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetError, setResetError] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);

  const box = all.data?.boxes.find((b) => b.id === boxId);
  const page = box ? box.pages.find((p) => p.id === pageId) ?? box.pages[0] : undefined;
  const rows = useMemo(
    () =>
      (all.data?.settings ?? []).filter(
        (s) =>
          s.box === boxId &&
          s.page === page?.id &&
          (!changedOnly || s.source === "company" || (s.override_count ?? 0) > 0),
      ),
    [all.data, boxId, page, changedOnly],
  );
  const selectedRows = rows.filter((r) => selected.has(r.key));

  // A person picked: one call returns every setting as they get it.
  useEffect(() => {
    if (!person) {
      setEffective(null);
      setLookupError(null);
      return;
    }
    let alive = true;
    setLookupLoading(true);
    setLookupError(null);
    getEffectiveSettings(person.id)
      .then((r) => alive && setEffective(Object.fromEntries(r.settings.map((s) => [s.key, s]))))
      .catch((e) => alive && setLookupError(parseApiError(e).message))
      .finally(() => alive && setLookupLoading(false));
    return () => {
      alive = false;
    };
  }, [person, all.dataUpdatedAt]);

  // A link to one setting (search, recent changes) scrolls to it and marks it briefly.
  useEffect(() => {
    const key = decodeURIComponent(hash.replace(/^#/, ""));
    if (!key || !rows.some((r) => r.key === key)) return;
    const el = document.getElementById(key);
    el?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    setHighlight(key);
    const t = window.setTimeout(() => setHighlight(null), 2500);
    return () => window.clearTimeout(t);
  }, [hash, rows]);

  useEffect(() => setSelected(new Set()), [boxId, pageId]);

  function onSaved(next: EngineSettings) {
    queryClient.setQueryData(SETTINGS_QUERY_KEY, next);
    queryClient.invalidateQueries({ queryKey: [...SETTINGS_QUERY_KEY, "recent"] });
  }

  function onOverridesChanged(key: string, count: number) {
    queryClient.setQueryData<EngineSettings>(SETTINGS_QUERY_KEY, (old) =>
      old
        ? {
            ...old,
            settings: old.settings.map((s) => (s.key === key ? { ...s, override_count: count } : s)),
          }
        : old,
    );
    queryClient.invalidateQueries({ queryKey: SETTINGS_QUERY_KEY });
  }

  async function doReset() {
    setResetting(true);
    setResetError(null);
    try {
      onSaved(await resetSettings(selectedRows.map((r) => r.key)));
      setSelected(new Set());
      setConfirmReset(false);
    } catch (e) {
      setResetError(parseApiError(e).message);
      setConfirmReset(false);
    } finally {
      setResetting(false);
    }
  }

  if (all.isLoading) {
    return (
      <SettingsLayout box={{ title: "Loading…", pages: [] }}>
        <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading settings">
          {Array.from({ length: 4 }, (_, i) => (
            <div key={i} className="h-24 animate-pulse rounded-card border border-border bg-surface-subtle" />
          ))}
        </div>
      </SettingsLayout>
    );
  }

  if (all.isError) {
    return (
      <SettingsLayout box={{ title: "Settings", pages: [] }}>
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-bg p-4">
          <p className="m-0 flex-1 text-body text-danger">Settings could not be loaded. {parseApiError(all.error).message}</p>
          <Button size="sm" variant="secondary" onClick={() => all.refetch()}>
            Try again
          </Button>
        </div>
      </SettingsLayout>
    );
  }

  if (!box || !page) {
    // A box this person may not open is never offered (S21); a typed address lands here.
    return (
      <SettingsLayout box={{ title: "Not available", pages: [] }}>
        <EmptyState
          title="This box is not available"
          description="It does not exist, or it holds nothing you can see."
          action={
            <Link to="/settings" className="text-accent">
              Back to Settings
            </Link>
          }
        />
      </SettingsLayout>
    );
  }

  if (pageId && pageId !== page.id) return <Navigate to={boxPath(box.id)} replace />;

  return (
    <SettingsLayout
      box={{
        title: box.name,
        pages: box.pages.map((p) => ({ label: p.name, to: boxPath(box.id, p.id) })),
      }}
    >
      <div className="flex flex-col gap-4">
        <header className="flex flex-wrap items-start gap-3">
          <span aria-hidden="true" className="text-2xl leading-none">
            {BOX_ICONS[box.id] ?? "⚙️"}
          </span>
          <div className="min-w-0 flex-1">
            <h1 className="m-0 text-page-title font-semibold text-text-primary">{page.name}</h1>
            <p className="m-0 text-caption text-text-secondary">{box.description}</p>
          </div>
        </header>

        <section
          aria-label="See settings as one person"
          className="flex flex-col gap-2 rounded-card border border-border bg-surface-subtle p-4"
        >
          <p className="m-0 text-label font-semibold text-text-primary">See it as one person</p>
          <p className="m-0 text-caption text-text-secondary">
            Pick an employee to see the value each setting gives them, and which rule decided it.
          </p>
          <div className="max-w-md">
            <PersonPicker label="Employee" value={person} onChange={setPerson} />
          </div>
          {lookupLoading && <p className="m-0 text-caption text-text-muted">Working out {person?.name}’s values…</p>}
          {lookupError && (
            <p role="alert" className="m-0 text-caption text-danger">
              {lookupError}
            </p>
          )}
        </section>

        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-caption text-text-secondary">
            <input type="checkbox" checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)} />
            Only what we changed
          </label>
          {selectedRows.length > 0 && (
            <Button size="sm" variant="secondary" onClick={() => setConfirmReset(true)}>
              Reset {selectedRows.length} selected to default
            </Button>
          )}
        </div>
        {resetError && (
          <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
            {resetError}
          </p>
        )}

        {rows.length === 0 ? (
          <EmptyState
            title={changedOnly ? "Nothing changed on this page" : "No settings here yet"}
            description={changedOnly ? "Every setting on this page still has its system default." : undefined}
          />
        ) : (
          <div className="flex flex-col gap-3">
            {rows.map((s) => (
              <SettingRow
                key={s.key}
                setting={s}
                effective={effective?.[s.key]}
                personName={person?.name}
                selected={selected.has(s.key)}
                onSelect={(on) =>
                  setSelected((prev) => {
                    const next = new Set(prev);
                    if (on) next.add(s.key);
                    else next.delete(s.key);
                    return next;
                  })
                }
                onSaved={onSaved}
                onOverridesChanged={onOverridesChanged}
                highlighted={highlight === s.key}
              />
            ))}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmReset}
        title={`Reset ${selectedRows.length} setting${selectedRows.length === 1 ? "" : "s"}?`}
        message={`These go back to their system defaults: ${selectedRows
          .map((r) => `${r.label} (${valueLabel(r, r.default)})`)
          .join("; ")}.`}
        confirmLabel="Reset to defaults"
        busy={resetting}
        onConfirm={doReset}
        onCancel={() => setConfirmReset(false)}
      />
    </SettingsLayout>
  );
}
