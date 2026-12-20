import type { NavScope, ResolvedItem } from "./moduleNav";

export interface CompanyNavCustomisation {
  /** Map of item href -> custom label */
  renamed?: Record<string, string>;
  /** List of item hrefs hidden company-wide (presentation only, not a permission) */
  hidden?: string[];
}

export interface PersonalNavCustomisation {
  /** List of pinned item hrefs (shown at the top of their scope) */
  pinned?: string[];
  /** Map of `${moduleId}:${scope}` -> ordered list of item hrefs */
  order?: Record<string, string[]>;
}

export interface CustomisedNavItem extends ResolvedItem {
  pinned?: boolean;
}

export function parseCompanyNavCustomisation(raw: unknown): CompanyNavCustomisation {
  if (typeof raw !== "string" || !raw.trim()) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object") return {};
    const obj = parsed as Record<string, unknown>;
    const renamed =
      obj.renamed && typeof obj.renamed === "object" && !Array.isArray(obj.renamed)
        ? Object.fromEntries(
            Object.entries(obj.renamed as Record<string, unknown>).filter(
              ([, v]) => typeof v === "string" && v.trim().length > 0,
            ) as [string, string][],
          )
        : undefined;
    const hidden = Array.isArray(obj.hidden)
      ? obj.hidden.filter((v): v is string => typeof v === "string")
      : undefined;
    return { renamed, hidden };
  } catch {
    return {};
  }
}

export function parsePersonalNavCustomisation(raw: unknown): PersonalNavCustomisation {
  if (typeof raw !== "string" || !raw.trim()) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object") return {};
    const obj = parsed as Record<string, unknown>;
    const pinned = Array.isArray(obj.pinned)
      ? obj.pinned.filter((v): v is string => typeof v === "string")
      : undefined;
    const order =
      obj.order && typeof obj.order === "object" && !Array.isArray(obj.order)
        ? Object.fromEntries(
            Object.entries(obj.order as Record<string, unknown>)
              .filter(([, v]) => Array.isArray(v))
              .map(([k, v]) => [k, (v as unknown[]).filter((x): x is string => typeof x === "string")]),
          )
        : undefined;
    return { pinned, order };
  } catch {
    return {};
  }
}

/**
 * Applies company-wide (rename, hide) and personal (reorder, pin) customisations
 * to already-permission-filtered nav items.
 *
 * Permission filtering MUST happen before this function is called so that
 * pinning or unhiding can never grant access to a route the user's permissions deny.
 */
export function applyNavCustomisation(
  moduleId: string,
  items: Record<NavScope, ResolvedItem[]>,
  company: CompanyNavCustomisation,
  personal: PersonalNavCustomisation,
): Record<NavScope, CustomisedNavItem[]> {
  const hiddenSet = new Set(company.hidden ?? []);
  const renamed = company.renamed ?? {};
  const pinnedSet = new Set(personal.pinned ?? []);

  const transformScope = (scope: NavScope): CustomisedNavItem[] => {
    const visible = items[scope]
      .filter((item) => !hiddenSet.has(item.href))
      .map((item) => ({
        ...item,
        label: renamed[item.href] ?? item.label,
        pinned: pinnedSet.has(item.href),
      }));

    const orderKey = `${moduleId}:${scope}`;
    const customOrder = personal.order?.[orderKey];
    let ordered = visible;
    if (customOrder && customOrder.length > 0) {
      const rank = new Map(customOrder.map((href, idx) => [href, idx]));
      ordered = [...visible].sort((a, b) => {
        const ra = rank.get(a.href);
        const rb = rank.get(b.href);
        if (ra !== undefined && rb !== undefined) return ra - rb;
        if (ra !== undefined) return -1;
        if (rb !== undefined) return 1;
        return 0;
      });
    }

    // Pinned items float to the top, preserving their relative order.
    const pinned = ordered.filter((i) => i.pinned);
    const unpinned = ordered.filter((i) => !i.pinned);
    return [...pinned, ...unpinned];
  };

  return {
    my: transformScope("my"),
    team: transformScope("team"),
    org: transformScope("org"),
  };
}
