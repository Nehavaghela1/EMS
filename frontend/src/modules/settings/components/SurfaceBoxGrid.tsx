import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button, EmptyState, PageHeader } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { getEngineSettings, SETTINGS_QUERY_KEY, type SettingBox } from "../engine/api";
import { BOX_ICONS, boxPath } from "../engine/boxes";
import { boxesForSurface, type SurfaceMeta } from "../engine/surfaces";

/** One settings box as a tile. The only place a box tile is drawn (package 18 catch-up). */
export function BoxTile({ box }: { box: SettingBox }) {
  return (
    <Link
      to={boxPath(box.id)}
      className="settings-tile ems-rise-in flex gap-3 rounded-card border border-border bg-surface p-4 text-text-primary no-underline hover:border-accent focus-visible:outline-2 focus-visible:outline-accent"
    >
      <span aria-hidden="true" className="text-2xl leading-none">
        {BOX_ICONS[box.id] ?? "⚙️"}
      </span>
      <span className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex items-center gap-2">
          <span className="text-body font-semibold">{box.name}</span>
          {box.changed_count > 0 && (
            <span
              className="rounded-full bg-accent-bg px-2 text-caption font-medium text-accent"
              title={`${box.changed_count} customised`}
            >
              {box.changed_count} changed
            </span>
          )}
        </span>
        <span className="text-caption text-text-secondary">{box.description}</span>
        <span className="text-caption text-text-muted">
          {box.setting_count} setting{box.setting_count === 1 ? "" : "s"}
        </span>
      </span>
    </Link>
  );
}

/** A plain link tile for a screen that is not a settings box (My account, Support…). */
export function LinkTile({ to, icon, title, description }: { to: string; icon: string; title: string; description: string }) {
  return (
    <Link
      to={to}
      className="settings-tile flex gap-3 rounded-card border border-border bg-surface p-4 text-text-primary no-underline hover:border-accent focus-visible:outline-2 focus-visible:outline-accent"
    >
      <span aria-hidden="true" className="text-2xl leading-none">
        {icon}
      </span>
      <span className="flex flex-col gap-1">
        <span className="text-body font-semibold">{title}</span>
        <span className="text-caption text-text-secondary">{description}</span>
      </span>
    </Link>
  );
}

/**
 * The header and box grid of one settings surface (S39, S40). Each surface screen
 * passes its own fixed `SurfaceMeta`; the boxes come from the server (only those holding
 * a setting this person may see), filtered by `boxesForSurface` to the ones it owns.
 * `extra` holds that screen's own tiles that are not settings boxes.
 */
export function SurfaceBoxGrid({ meta, extra }: { meta: SurfaceMeta; extra?: ReactNode }) {
  const all = useQuery({ queryKey: SETTINGS_QUERY_KEY, queryFn: () => getEngineSettings() });
  const boxes = boxesForSurface(meta.id, all.data?.boxes ?? []);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={meta.label}
        description={meta.description}
        actions={
          <Link to="/settings" className="text-caption text-accent no-underline hover:underline">
            All settings
          </Link>
        }
      />

      {all.isLoading && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-label={`Loading ${meta.label}`}>
          {Array.from({ length: Math.min(meta.boxes.length, 6) || 3 }, (_, i) => (
            <div key={i} className="h-28 animate-pulse rounded-card border border-border bg-surface-subtle" />
          ))}
        </div>
      )}

      {all.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-card border border-danger/30 bg-danger-bg p-4">
          <p className="m-0 flex-1 text-body text-danger">
            {meta.label} could not be loaded. {parseApiError(all.error).message}
          </p>
          <Button size="sm" variant="secondary" onClick={() => all.refetch()}>
            Try again
          </Button>
        </div>
      )}

      {all.data && (
        <section aria-label={`${meta.label} boxes`} className="flex flex-col gap-3">
          {boxes.length === 0 && !extra ? (
            <EmptyState
              title="Nothing to configure here yet"
              description={`No ${meta.label.toLowerCase()} box holds a setting you can see. Ask your administrator if you expected one.`}
              action={
                <Link to="/settings" className="text-accent">
                  Back to Settings
                </Link>
              }
            />
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {boxes.map((b) => (
                <BoxTile key={b.id} box={b} />
              ))}
              {extra}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
