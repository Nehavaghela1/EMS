import { useRef, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { groupForPath, isOutbound, itemForPath, tabLabel, visibleNav } from "./settingsNav";

/** Read by screen readers, not shown: the ↗ arrow alone says nothing to them. */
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

/**
 * The Settings area (10.1c): two rows of navigation across the top, the page below at
 * full width. Row 1: one tab per menu group the person may open. Row 2: the active
 * group's items as plain links (hidden when the group has a single item). The active
 * tab and item come from the address, never from component state.
 */
export interface SettingsBoxNav {
  title: string;
  pages: { label: string; to: string }[];
}

/**
 * Package 11: inside a box of the settings grid the same shell is used (S23, S63). Row 1
 * is the way back to the grid and the box's name; row 2 its pages, shown only when it
 * has two or more (S61).
 */
function BoxShell({ box, children }: { box: SettingsBoxNav; children: ReactNode }) {
  const { pathname } = useLocation();
  const here = pathname.replace(/\/+$/, "");
  const active = box.pages.find((p) => p.to === here) ?? box.pages[0];
  return (
    <div className="settings-area">
      <nav aria-label="Settings" className="settings-nav">
        <div className="settings-tabs-scroll">
          <ol className="settings-breadcrumb" aria-label="Breadcrumb">
            <li>
              <Link to="/settings" className="settings-sublink">
                Settings
              </Link>
            </li>
            <li aria-current="page" className="settings-breadcrumb-current">
              {box.title}
            </li>
          </ol>
        </div>
        {box.pages.length > 1 && (
          <ul className="settings-subnav" aria-label={`${box.title} pages`}>
            {box.pages.map((p) => (
              <li key={p.to}>
                <Link
                  to={p.to}
                  aria-current={p === active ? "page" : undefined}
                  className={`settings-sublink${p === active ? " is-active" : ""}`}
                >
                  {p.label}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </nav>
      <div className="settings-content">{children}</div>
    </div>
  );
}

export function SettingsLayout({ children, box }: { children: ReactNode; box?: SettingsBoxNav }) {
  if (box) return <BoxShell box={box}>{children}</BoxShell>;
  return <GroupShell>{children}</GroupShell>;
}

function GroupShell({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const groups = visibleNav(user);
  const active = groupForPath(pathname, groups) ?? groups[0];
  const activeItem = active ? itemForPath(pathname, active) : undefined;
  const tabs = useRef<(HTMLAnchorElement | null)[]>([]);

  function onKey(e: KeyboardEvent<HTMLAnchorElement>, index: number) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const step = e.key === "ArrowRight" ? 1 : -1;
    tabs.current[(index + step + groups.length) % groups.length]?.focus();
  }

  return (
    <div className="settings-area">
      <nav aria-label="Settings" className="settings-nav">
        <div className="settings-tabs-scroll">
          <div role="tablist" aria-label="Settings groups" className="settings-tabs">
            {groups.map((g, i) => {
              const selected = g === active;
              return (
                <Link
                  key={g.title}
                  ref={(el) => {
                    tabs.current[i] = el;
                  }}
                  to={g.items[0].to}
                  role="tab"
                  aria-selected={selected}
                  tabIndex={selected ? 0 : -1}
                  onKeyDown={(e) => onKey(e, i)}
                  className={`settings-tab${selected ? " is-active" : ""}`}
                >
                  {tabLabel(g)}
                </Link>
              );
            })}
          </div>
        </div>
        {active && active.items.length > 1 && (
          <ul className="settings-subnav" aria-label={`${active.title} pages`}>
            {active.items.map((item) => (
              <li key={item.to}>
                <Link
                  to={item.to}
                  aria-current={item === activeItem ? "page" : undefined}
                  className={`settings-sublink${item === activeItem ? " is-active" : ""}`}
                >
                  {item.label}
                  {isOutbound(item) && (
                    <>
                      <span className="settings-outbound" title="Opens outside Settings" aria-hidden="true">
                        {" "}↗
                      </span>
                      <span style={SR_ONLY_STYLE}>{", opens outside Settings"}</span>
                    </>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </nav>
      <div className="settings-content">{children}</div>
    </div>
  );
}
