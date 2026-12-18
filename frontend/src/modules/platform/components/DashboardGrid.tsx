import { useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getDashboardLayout,
  saveDashboardLayout,
  type DashboardCardSetting,
  type DashboardLayout,
  type DashboardType,
} from "../api";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";

/**
 * Package UI-03: the card grid every dashboard draws. A card the person may not see
 * the data for is not passed in at all (`allowed: false` drops it): absent, not empty.
 *
 * The arrangement (order and which cards show) is saved on the server per user and
 * dashboard type (`dashboard_layouts`, GET/PUT /dashboard-layouts/{type}), so it
 * follows the user to a new device. Never browser storage.
 */
export type CardSize = "small" | "medium" | "half" | "full";

export interface DashboardCardDef {
  /** Stable key, lower case and underscores: what the saved layout stores. */
  id: string;
  title: string;
  size: CardSize;
  /** Whether the person may see this card's data. False: the card is not drawn. */
  allowed: boolean;
  render: () => ReactNode;
}

const SPAN: Record<CardSize, number> = { small: 4, medium: 8, half: 6, full: 12 };

/** Saved order first (cards still offered), then any card the save does not know. */
export function arrange(cards: DashboardCardDef[], saved: DashboardCardSetting[]): DashboardCardSetting[] {
  const offered = new Set(cards.map((c) => c.id));
  const out: DashboardCardSetting[] = [];
  const seen = new Set<string>();
  for (const s of saved) {
    if (offered.has(s.id) && !seen.has(s.id)) {
      out.push({ id: s.id, visible: s.visible });
      seen.add(s.id);
    }
  }
  for (const c of cards) if (!seen.has(c.id)) out.push({ id: c.id, visible: true });
  return out;
}

export function DashboardGrid({ type, cards }: { type: DashboardType; cards: DashboardCardDef[] }) {
  const queryClient = useQueryClient();
  const canSave = useCan("platform.dashboard_layouts", "operate");
  const allowed = useMemo(() => cards.filter((c) => c.allowed), [cards]);
  const byId = useMemo(() => new Map(allowed.map((c) => [c.id, c])), [allowed]);

  const layoutQuery = useQuery({
    queryKey: ["dashboard-layout", type],
    queryFn: () => getDashboardLayout(type),
  });
  const order = arrange(allowed, layoutQuery.data?.cards ?? []);

  const [editing, setEditing] = useState<DashboardCardSetting[] | null>(null);
  const save = useMutation({
    mutationFn: (next: DashboardCardSetting[]) => saveDashboardLayout(type, next),
    onSuccess: (saved: DashboardLayout) => {
      queryClient.setQueryData(["dashboard-layout", type], saved);
      setEditing(null);
    },
  });

  function move(index: number, by: -1 | 1) {
    if (!editing) return;
    const next = [...editing];
    const [row] = next.splice(index, 1);
    next.splice(index + by, 0, row);
    setEditing(next);
  }

  // Wait for the saved arrangement: drawing the default first would flash cards the
  // person hid. A failed read falls back to the default order.
  if (layoutQuery.isLoading) return <p className="text-muted">Loading dashboard…</p>;

  const shown = order.filter((s) => s.visible);
  return (
    <section aria-label="Dashboard">
      {canSave && (
        <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: "0.5rem" }}>
          {!editing && (
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(order)}>
              Customize
            </button>
          )}
        </div>
      )}

      {editing && (
        <div role="dialog" aria-label="Customize dashboard" className="card" style={{ marginBottom: "1rem" }}>
          <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: "0.35rem" }}>
            {editing.map((row, i) => (
              <li key={row.id} style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                <label style={{ flex: 1, display: "flex", gap: "0.4rem", alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={row.visible}
                    onChange={(e) =>
                      setEditing(editing.map((r) => (r.id === row.id ? { ...r, visible: e.target.checked } : r)))
                    }
                  />
                  {byId.get(row.id)?.title}
                </label>
                {i > 0 && (
                  <button type="button" className="btn btn-sm btn-ghost" aria-label={`Move ${byId.get(row.id)?.title} up`} onClick={() => move(i, -1)}>
                    ↑
                  </button>
                )}
                {i < editing.length - 1 && (
                  <button type="button" className="btn btn-sm btn-ghost" aria-label={`Move ${byId.get(row.id)?.title} down`} onClick={() => move(i, 1)}>
                    ↓
                  </button>
                )}
              </li>
            ))}
          </ul>
          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.75rem" }}>
            <button type="button" className="btn btn-sm btn-primary" disabled={save.isPending} onClick={() => save.mutate(editing)}>
              Save layout
            </button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(null)}>
              Cancel
            </button>
          </div>
          {save.isError && (
            <p role="alert" style={{ color: "#b91c1c", fontSize: "0.82rem" }}>
              {parseApiError(save.error).message}
            </p>
          )}
        </div>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "repeat(12, minmax(0, 1fr))", gap: "1rem" }}>
        {shown.map((s) => {
          const card = byId.get(s.id);
          if (!card) return null;
          return (
            <div
              key={card.id}
              data-card={card.id}
              className="card"
              style={{ gridColumn: `span ${SPAN[card.size]}`, minWidth: 0, padding: "1rem" }}
            >
              <h3 style={{ margin: "0 0 0.6rem", fontSize: "0.95rem", fontWeight: 700 }}>{card.title}</h3>
              {card.render()}
            </div>
          );
        })}
      </div>
    </section>
  );
}
