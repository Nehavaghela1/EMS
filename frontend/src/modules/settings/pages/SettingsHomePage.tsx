import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, EmptyState, PageHeader } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useAuth } from "../../../app/auth-context";
import { visibleNav } from "../layout/settingsNav";
import {
  getEngineSettings,
  getRecentChanges,
  searchSettings,
  SETTINGS_QUERY_KEY,
  type SearchResult,
} from "../engine/api";
import { boxPath } from "../engine/boxes";
import { changedOn, valueLabel } from "../engine/format";
import { downloadSettingsExport, ImportSettingsDrawer } from "../engine/ImportSettingsDrawer";
import { SETTINGS_SURFACES, type SettingsSurface } from "../engine/surfaces";
import { canOpen } from "../../../app/routeAccess";
import { LinkTile } from "../components/SurfaceBoxGrid";

const SURFACE_ICONS: Record<SettingsSurface, string> = { employee: "👤", manager: "🧑‍🤝‍🧑", hr: "👥", admin: "🏢" };

/**
 * `/settings`: the chooser. It links to each settings surface this person may open
 * (`/settings/my`, `/team`, `/hr`, `/admin`); the boxes themselves live on those four
 * screens. Search, "only what we changed", recent changes and import/export stay here
 * because they cross every surface (S22).
 */
export function SettingsHomePage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const searchRef = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [changedOnly, setChangedOnly] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const all = useQuery({ queryKey: SETTINGS_QUERY_KEY, queryFn: () => getEngineSettings() });
  const recent = useQuery({ queryKey: [...SETTINGS_QUERY_KEY, "recent"], queryFn: () => getRecentChanges(6) });

  const term = q.trim().toLowerCase();
  useEffect(() => {
    if (term.length < 2) {
      setResults(null);
      setSearchError(null);
      return;
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      searchSettings(term)
        .then((r) => alive && setResults(r))
        .catch((e) => alive && setSearchError(parseApiError(e).message));
    }, 200);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [term]);

  const boxes = all.data?.boxes ?? [];
  // A surface is offered when it opens for this person (the same rule the route uses).
  const surfaces = SETTINGS_SURFACES.filter((s) => canOpen(user, s.path));
  const changed = useMemo(
    () => (all.data?.settings ?? []).filter((s) => s.source === "company" || (s.override_count ?? 0) > 0),
    [all.data],
  );
  const canImport = (all.data?.settings ?? []).some((s) => s.editable && s.importable);
  const screens = visibleNav(user).filter((g) => g.title !== "My account");
  const boxName = (id: string) => boxes.find((b) => b.id === id)?.name ?? id;

  function onSearchKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Escape" && q) {
      e.preventDefault();
      e.stopPropagation();
      setQ("");
    }
  }

  async function onExport() {
    setExporting(true);
    setExportError(null);
    try {
      await downloadSettingsExport();
    } catch (e) {
      setExportError(parseApiError(e).message);
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Settings"
        description="Everything your company can configure, in one place. Open a box to see its settings, where each value came from, and who changed it."
        actions={
          all.data && all.data.settings.length > 0 ? (
            <div className="flex gap-2">
              <Button size="sm" variant="secondary" onClick={onExport} disabled={exporting}>
                {exporting ? "Exporting…" : "Export"}
              </Button>
              {canImport && (
                <Button size="sm" variant="secondary" onClick={() => setImportOpen(true)}>
                  Import
                </Button>
              )}
            </div>
          ) : undefined
        }
      />
      {exportError && (
        <p role="alert" className="m-0 rounded-control bg-danger-bg px-3 py-2 text-caption text-danger">
          {exportError}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <input
          ref={searchRef}
          type="search"
          aria-label="Search settings"
          placeholder="Search settings — try “overtime” or “pay day”"
          className="min-w-[16rem] flex-1 rounded-control border border-border bg-surface px-3 py-2 text-body text-text-primary focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={onSearchKey}
        />
        {all.data && (
          <label className="flex items-center gap-2 text-caption text-text-secondary">
            <input type="checkbox" checked={changedOnly} onChange={(e) => setChangedOnly(e.target.checked)} />
            Only what we changed ({changed.length})
          </label>
        )}
      </div>

      {term.length >= 2 && (
        <section aria-label="Matching settings" className="ems-rise-in flex flex-col gap-2">
          <h2 className="m-0 text-label font-semibold text-text-primary">Settings that match</h2>
          {searchError && <p className="m-0 text-caption text-danger">{searchError}</p>}
          {results === null && !searchError && <p className="m-0 text-caption text-text-muted">Searching…</p>}
          {results !== null && results.length === 0 && (
            <p className="m-0 text-caption text-text-muted">No setting matches “{q.trim()}”.</p>
          )}
          {results !== null && results.length > 0 && (
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {results.map((r) => (
                <li key={r.key}>
                  <Link
                    to={`${boxPath(r.box, r.page)}#${r.key}`}
                    className="flex flex-wrap items-baseline gap-2 rounded-control px-3 py-2 text-body text-text-primary no-underline hover:bg-surface-subtle"
                  >
                    <span className="font-medium">{r.label}</span>
                    <span className="text-caption text-text-muted">
                      {r.box_name} › {r.page_name}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {all.isLoading && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-label="Loading settings">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="h-28 animate-pulse rounded-card border border-border bg-surface-subtle" />
          ))}
        </div>
      )}

      {all.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-bg p-4">
          <p className="m-0 flex-1 text-body text-danger">Settings could not be loaded. {parseApiError(all.error).message}</p>
          <Button size="sm" variant="secondary" onClick={() => all.refetch()}>
            Try again
          </Button>
        </div>
      )}

      {all.data && changedOnly && (
        <section aria-label="Changed from default" className="ems-rise-in flex flex-col gap-2">
          {changed.length === 0 ? (
            <EmptyState title="Nothing changed yet" description="Every setting still has its system default." />
          ) : (
            <ul className="m-0 flex list-none flex-col gap-1 p-0">
              {changed.map((s) => (
                <li key={s.key}>
                  <Link
                    to={`${boxPath(s.box, s.page)}#${s.key}`}
                    className="flex flex-wrap items-baseline gap-2 rounded-control px-3 py-2 text-body text-text-primary no-underline hover:bg-surface-subtle"
                  >
                    <span className="font-medium">{s.label}</span>
                    <span className="text-text-secondary">{valueLabel(s, s.value)}</span>
                    {(s.override_count ?? 0) > 0 && (
                      <span className="text-caption text-accent">
                        {s.override_count} override{s.override_count === 1 ? "" : "s"}
                      </span>
                    )}
                    <span className="text-caption text-text-muted">{boxName(s.box)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {all.data && !changedOnly && (
        <section aria-label="Settings areas" className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {surfaces.map((s) => (
            <LinkTile key={s.id} to={s.path} icon={SURFACE_ICONS[s.id]} title={s.label} description={s.description} />
          ))}
        </section>
      )}

      {all.data && !changedOnly && term.length < 2 && (recent.data?.length ?? 0) > 0 && (
        <section aria-label="Recently changed" className="flex flex-col gap-2">
          <h2 className="m-0 text-label font-semibold text-text-primary">Recently changed</h2>
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {recent.data!.map((e, i) => (
              <li key={`${e.key}-${e.at}-${i}`}>
                <Link
                  to={`${boxPath(e.box, e.page)}#${e.key}`}
                  className="flex flex-wrap items-baseline gap-2 rounded-control px-3 py-1.5 text-body text-text-primary no-underline hover:bg-surface-subtle"
                >
                  <span className="font-medium">{e.label}</span>
                  <span className="text-caption text-text-muted">
                    {e.actor ?? "Someone"} · {changedOn(e.at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {screens.length > 0 && term.length < 2 && !changedOnly && (
        <section aria-label="All settings screens" className="flex flex-col gap-2 border-t border-border pt-4">
          <h2 className="m-0 text-label font-semibold text-text-primary">All settings screens</h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {screens.map((g) => (
              <div key={g.title} className="flex flex-col gap-1">
                <h3 className="m-0 text-caption font-semibold uppercase tracking-wide text-text-muted">{g.title}</h3>
                <ul className="m-0 flex list-none flex-col p-0">
                  {g.items.map((item) => (
                    <li key={item.to}>
                      <Link to={item.to} className="text-body text-accent no-underline hover:underline">
                        {item.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      )}

      {importOpen && (
        <ImportSettingsDrawer
          open={importOpen}
          onClose={() => setImportOpen(false)}
          onImported={() => queryClient.invalidateQueries({ queryKey: SETTINGS_QUERY_KEY })}
        />
      )}
    </div>
  );
}
