import { useRef, type KeyboardEvent, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { groupForPath } from "./settingsNav";

/** The Settings area: horizontal group tabs above the active settings page. */
export function SettingsLayout({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const tabRefs = useRef<(HTMLAnchorElement | null)[]>([]);
  const currentGroup = groupForPath(user, pathname);
  const tabs = currentGroup && currentGroup.items.length > 1 ? currentGroup.items : [];

  function handleKeyDown(e: KeyboardEvent<HTMLAnchorElement>, index: number) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const delta = e.key === "ArrowRight" ? 1 : -1;
    const nextIndex = (index + delta + tabs.length) % tabs.length;
    tabRefs.current[nextIndex]?.focus();
  }

  return (
    <div className="flex min-h-full flex-col bg-white">
      {tabs.length > 0 && (
        <div className="relative border-b border-slate-200 bg-slate-50/70">
          <div
            role="tablist"
            aria-label={currentGroup?.title ?? "Settings"}
            className="flex items-center overflow-x-auto whitespace-nowrap px-4 scrollbar-none"
          >
            {tabs.map((item, idx) => {
              const isActive = pathname === item.to || pathname.startsWith(item.to + "/");
              return (
                <NavLink
                  key={item.to}
                  ref={(el) => {
                    tabRefs.current[idx] = el;
                  }}
                  to={item.to}
                  end
                  role="tab"
                  aria-selected={isActive}
                  aria-current={isActive ? "page" : undefined}
                  onKeyDown={(e) => handleKeyDown(e, idx)}
                  className={`-mb-px shrink-0 border-b-2 px-4 py-3 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-500 ${
                    isActive
                      ? "border-indigo-600 font-medium text-slate-900"
                      : "border-transparent text-slate-500 hover:text-slate-800"
                  }`}
                >
                  {item.label}
                  {item.external && (
                    <>
                      <span aria-hidden="true" className="ml-1 text-xs text-slate-400">
                        ↗
                      </span>
                      <span className="sr-only"> opens outside Settings</span>
                    </>
                  )}
                </NavLink>
              );
            })}
          </div>
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 left-0 w-4 bg-gradient-to-r from-slate-50/90 to-transparent"
          />
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 right-0 w-4 bg-gradient-to-l from-slate-50/90 to-transparent"
          />
        </div>
      )}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
