import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "./auth-context";
import {
  SCOPE_ORDER,
  activeItem,
  moduleForPath,
  scopeLabel,
  visibleScopeItems,
  type NavScope,
} from "./moduleNav";

/**
 * Package 9A Part A: hovering (or focusing) a rail icon opens a card listing that
 * module's scopes; choosing a scope shows its items; choosing an item navigates and
 * closes the card. Everything comes from MODULE_NAV through the same permission filter
 * as ScopeNav, so an item the person cannot open is absent, and a module with nothing
 * visible opens no card. The horizontal sub-navbar stays: this card is for getting
 * somewhere, the sub-navbar shows where you are.
 *
 * Keyboard: Tab moves along the rail; Enter, Space or ArrowRight opens the card and
 * moves into it; ArrowUp/ArrowDown move inside a column, ArrowRight/ArrowLeft move
 * between the scope column and the item column; Escape closes and returns focus to
 * the rail icon. Touch: the first tap opens the card, a tap on an item navigates.
 */
export function RailFlyout({
  to,
  label,
  children,
}: {
  /** The rail icon's address: decides which module's navigation the card shows. */
  to: string;
  label: string;
  children: ReactNode;
}) {
  const { user } = useAuth();
  const { pathname, search } = useLocation();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<NavScope | null>(null);
  const [top, setTop] = useState(0);
  const [left, setLeft] = useState(0);
  const wrapRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const quietFocus = useRef(false);

  const mod = moduleForPath(to.split("?")[0]);
  const items = mod ? visibleScopeItems(user, mod) : null;
  const scopes = items ? SCOPE_ORDER.filter((s) => items[s].length > 0) : [];
  const hasCard = Boolean(mod && items && scopes.length > 0);

  const here =
    items && activeItem(scopes.flatMap((s) => items[s]), pathname, search);
  const scope: NavScope | null = chosen ?? here?.scope ?? scopes[0] ?? null;

  useEffect(() => {
    setOpen(false);
    setChosen(null);
  }, [pathname, search]);

  useEffect(() => {
    if (!open) return;
    const onScroll = () => {
      setOpen(false);
      setChosen(null);
    };
    window.addEventListener("scroll", onScroll, true);
    return () => window.removeEventListener("scroll", onScroll, true);
  }, [open]);

  function place() {
    const rect = wrapRef.current?.getBoundingClientRect();
    if (!rect) return;
    const cardWidth = 360;
    const cardHeight = 320;
    const fitsRight = rect.right + 6 + cardWidth <= window.innerWidth;
    const nextLeft = fitsRight ? rect.right + 6 : Math.max(8, rect.left - cardWidth - 6);
    const nextTop = Math.min(rect.top, Math.max(8, window.innerHeight - cardHeight - 8));
    setTop(nextTop);
    setLeft(nextLeft);
  }

  function show() {
    if (!hasCard) return;
    place();
    setOpen(true);
  }

  function close(returnFocus = false) {
    setOpen(false);
    setChosen(null);
    if (returnFocus) {
      // Focus goes back to the rail icon without reopening the card it just closed.
      quietFocus.current = true;
      wrapRef.current?.querySelector<HTMLElement>("a,button")?.focus();
      quietFocus.current = false;
    }
  }

  function focusIn(column: "scopes" | "items", index = 0) {
    // After the card renders.
    window.setTimeout(() => {
      const nodes = cardRef.current?.querySelectorAll<HTMLElement>(
        `[data-flyout-col="${column}"]`,
      );
      nodes?.[Math.max(0, Math.min(index, (nodes?.length ?? 1) - 1))]?.focus();
    }, 0);
  }

  function onTriggerKey(e: KeyboardEvent<HTMLDivElement>) {
    if (!hasCard) return;
    const target = e.target as HTMLElement;
    if (cardRef.current?.contains(target)) return;
    if (e.key === "Enter" || e.key === " " || e.key === "ArrowRight") {
      e.preventDefault();
      show();
      focusIn("scopes", Math.max(0, scope ? scopes.indexOf(scope) : 0));
    } else if (e.key === "Escape") {
      close();
    }
  }

  function onCardKey(e: KeyboardEvent<HTMLDivElement>) {
    const target = e.target as HTMLElement;
    const column = target.dataset.flyoutCol as "scopes" | "items" | undefined;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close(true);
      return;
    }
    if (!column) return;
    const nodes = Array.from(
      cardRef.current?.querySelectorAll<HTMLElement>(`[data-flyout-col="${column}"]`) ?? [],
    );
    const index = nodes.indexOf(target);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const next = nodes[(index + (e.key === "ArrowDown" ? 1 : nodes.length - 1)) % nodes.length];
      next?.focus();
      if (column === "scopes" && next?.dataset.scope) setChosen(next.dataset.scope as NavScope);
    } else if (e.key === "ArrowRight" && column === "scopes") {
      e.preventDefault();
      focusIn("items");
    } else if (e.key === "ArrowLeft" && column === "items") {
      e.preventDefault();
      focusIn("scopes", scope ? scopes.indexOf(scope) : 0);
    }
  }

  return (
    <div
      ref={wrapRef}
      onMouseEnter={show}
      onMouseLeave={() => close()}
      onFocus={(e) => {
        if (!quietFocus.current && !cardRef.current?.contains(e.target as Node)) show();
      }}
      onBlur={(e) => {
        if (!wrapRef.current?.contains(e.relatedTarget as Node | null)) close();
      }}
      onKeyDown={onTriggerKey}
      onTouchStart={(e) => {
        // First tap opens the card instead of navigating; a tap inside it acts normally.
        if (hasCard && !open && !cardRef.current?.contains(e.target as Node)) {
          e.preventDefault();
          show();
        }
      }}
    >
      {children}
      {open && mod && items && scope && (
        <div
          ref={cardRef}
          role="menu"
          aria-label={`${label} navigation`}
          onKeyDown={onCardKey}
          className="fixed z-50 flex min-w-[22rem] overflow-hidden rounded-lg border border-slate-200 bg-white text-slate-800 shadow-xl"
          style={{ top, left }}
        >
          <ul className="w-44 border-r border-slate-100 bg-slate-50 py-2" aria-label="Sections">
            {scopes.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  role="menuitem"
                  data-flyout-col="scopes"
                  data-scope={s}
                  aria-haspopup="menu"
                  aria-expanded={s === scope}
                  onMouseEnter={() => setChosen(s)}
                  onFocus={() => setChosen(s)}
                  onClick={() => {
                    setChosen(s);
                    focusIn("items");
                  }}
                  className={`flex w-full items-center justify-between px-3 py-2 text-left text-sm ${
                    s === scope
                      ? "bg-white font-semibold text-sky-700"
                      : "text-slate-600 hover:bg-white"
                  }`}
                >
                  {scopeLabel(mod, s)}
                  <span aria-hidden="true">›</span>
                </button>
              </li>
            ))}
          </ul>
          <ul className="flex-1 py-2" aria-label={`${scopeLabel(mod, scope)} items`}>
            {items[scope].map((item) => (
              <li key={`${item.scope}-${item.label}`}>
                <Link
                  to={item.href}
                  role="menuitem"
                  data-flyout-col="items"
                  aria-current={here?.href === item.href ? "page" : undefined}
                  onClick={() => close()}
                  className={`block px-4 py-2 text-sm hover:bg-sky-50 focus:bg-sky-50 focus:outline-none ${
                    here?.href === item.href ? "font-semibold text-sky-700" : "text-slate-700"
                  }`}
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
