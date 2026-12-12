import { useRef, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { groupForPath } from "./settingsNav";

const SR_ONLY_STYLE: CSSProperties = {
  position: "absolute",
  width: "1px",
  height: "1px",
  padding: 0,
  margin: "-1px",
  overflow: "hidden",
  clip: "rect(0, 0, 0, 0)",
  whiteSpace: "nowrap",
  border: 0,
};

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
    <div style={{ display: "flex", flexDirection: "column", minHeight: "100%", background: "#ffffff" }}>
      {tabs.length > 0 && (
        <div
          style={{
            position: "relative",
            borderBottom: "1px solid #e2e8f0",
            background: "#f8fafc",
          }}
        >
          <div
            role="tablist"
            aria-label={currentGroup?.title ?? "Settings"}
            style={{
              display: "flex",
              alignItems: "center",
              overflowX: "auto",
              whiteSpace: "nowrap",
              padding: "0 1rem",
            }}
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
                  style={{
                    flexShrink: 0,
                    marginBottom: "-1px",
                    borderBottom: isActive
                      ? "2px solid var(--color-primary, #4f46e5)"
                      : "2px solid transparent",
                    padding: "0.75rem 1rem",
                    fontSize: "0.875rem",
                    fontWeight: isActive ? 500 : 400,
                    color: isActive ? "#0f172a" : "#64748b",
                    textDecoration: "none",
                    transition: "color 0.15s ease",
                  }}
                >
                  {item.label}
                  {item.external && (
                    <>
                      <span
                        aria-hidden="true"
                        style={{ marginLeft: "0.25rem", fontSize: "0.75rem", color: "#94a3b8" }}
                      >
                        ↗
                      </span>
                      <span style={SR_ONLY_STYLE}> opens outside Settings</span>
                    </>
                  )}
                </NavLink>
              );
            })}
          </div>
          <div
            aria-hidden="true"
            style={{
              pointerEvents: "none",
              position: "absolute",
              top: 0,
              bottom: 0,
              left: 0,
              width: "16px",
              background: "linear-gradient(to right, rgba(248, 250, 252, 0.9), transparent)",
            }}
          />
          <div
            aria-hidden="true"
            style={{
              pointerEvents: "none",
              position: "absolute",
              top: 0,
              bottom: 0,
              right: 0,
              width: "16px",
              background: "linear-gradient(to left, rgba(248, 250, 252, 0.9), transparent)",
            }}
          />
        </div>
      )}
      <div style={{ minWidth: 0, flex: 1 }}>{children}</div>
    </div>
  );
}
