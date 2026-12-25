import { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "./auth-context";
import {
  SCOPE_ORDER,
  activeItem,
  moduleForPath,
  rememberModuleAddress,
  scopeLabel,
  visibleScopeItems,
  type NavScope,
  type ResolvedItem,
} from "./moduleNav";

/**
 * The scope tabs (My Space · Team · Organization) and the sub-navbar of the module
 * the current address belongs to, drawn from MODULE_NAV. A tab is drawn only when
 * the person has at least one item in it; an item only when its screen opens and the
 * grant reaches that scope. Nothing is drawn for a screen outside every module.
 */
/** The item whose address is the longest path prefix of `pathname`. */
function parentItem(items: ResolvedItem[], pathname: string): ResolvedItem | undefined {
  let best: ResolvedItem | undefined;
  let bestLen = -1;
  for (const item of items) {
    const path = item.href.split("?")[0];
    if (pathname.startsWith(`${path}/`) && path.length > bestLen) {
      best = item;
      bestLen = path.length;
    }
  }
  return best;
}

export function ScopeNav() {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  const mod = moduleForPath(pathname);
  const modId = mod?.id;
  useEffect(() => {
    if (modId) rememberModuleAddress(modId, `${pathname}${search}`);
  }, [modId, pathname, search]);
  if (!mod) return null;

  const items = visibleScopeItems(user, mod);
  const scopes = SCOPE_ORDER.filter((s) => items[s].length > 0);
  if (scopes.length === 0) return null;

  const all: ResolvedItem[] = scopes.flatMap((s) => items[s]);
  // The page on screen; on a bare address ("/dashboard") the first item at that path; on
  // a page under an item ("/employees/onboarding/invites") the item it sits under.
  const current =
    activeItem(all, pathname, search) ?? all.find((i) => i.href.split("?")[0] === pathname) ?? parentItem(all, pathname);
  const activeScope: NavScope = current?.scope ?? scopes[0];

  return (
    <nav aria-label={`${mod.label} sections`} className="scope-nav" style={{ flexShrink: 0 }}>
      <div
        role="tablist"
        aria-label="Scope"
        style={{
          display: "flex",
          gap: "0.25rem",
          background: "#1e293b",
          padding: "0 2rem",
        }}
      >
        {scopes.map((s) => {
          const selected = s === activeScope;
          return (
            <Link
              key={s}
              role="tab"
              aria-selected={selected}
              to={items[s][0].href}
              style={{
                padding: "0.55rem 1rem",
                fontSize: "0.84rem",
                fontWeight: selected ? 600 : 500,
                color: selected ? "#ffffff" : "#cbd5e1",
                background: selected ? "rgba(255,255,255,0.12)" : "transparent",
                borderBottom: selected ? "2px solid #38bdf8" : "2px solid transparent",
                textDecoration: "none",
              }}
            >
              {scopeLabel(mod, s)}
            </Link>
          );
        })}
      </div>
      <ul
        aria-label={`${scopeLabel(mod, activeScope)} items`}
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "0.25rem",
          listStyle: "none",
          margin: 0,
          padding: "0 2rem",
          background: "var(--color-surface, #ffffff)",
          borderBottom: "1px solid var(--color-border, #e2e8f0)",
        }}
      >
        {items[activeScope].map((item) => {
          const on = current?.href === item.href;
          return (
            <li key={`${item.scope}-${item.label}`}>
              <Link
                to={item.href}
                aria-current={on ? "page" : undefined}
                style={{
                  display: "inline-block",
                  padding: "0.5rem 0.85rem",
                  fontSize: "0.86rem",
                  fontWeight: on ? 600 : 500,
                  color: on ? "#2563eb" : "#64748b",
                  borderBottom: on ? "2px solid #2563eb" : "2px solid transparent",
                  textDecoration: "none",
                }}
              >
                {item.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
