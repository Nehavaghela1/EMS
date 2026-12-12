import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { visibleNav } from "./settingsNav";

/** The Settings area (10.1): its own menu on the left, one page of settings on the right. */
export function SettingsLayout({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const groups = visibleNav(user);
  return (
    <div className="flex min-h-full bg-white">
      <nav aria-label="Settings" className="w-60 shrink-0 border-r border-slate-200 py-4">
        {groups.map((g) => (
          <div key={g.title} className="mb-4">
            <div className="px-4 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">{g.title}</div>
            <ul>
              {g.items.map((i) => (
                <li key={i.to}>
                  <NavLink
                    to={i.to}
                    end
                    className={({ isActive }) =>
                      `block px-4 py-1.5 text-sm ${isActive ? "bg-indigo-50 text-indigo-700 font-medium" : "text-slate-700 hover:bg-slate-50"}`
                    }
                  >
                    {i.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="flex-1 min-w-0">{children}</div>
    </div>
  );
}
