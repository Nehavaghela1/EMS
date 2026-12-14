import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { visibleNav } from "./settingsNav";

/** The Settings area (10.1): its own menu on the left, one page of settings on the right. */
export function SettingsLayout({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  const groups = visibleNav(user)
    .map((g) => ({
      ...g,
      items: q
        ? g.items.filter(
            (i) => i.label.toLowerCase().includes(q) || g.title.toLowerCase().includes(q)
          )
        : g.items,
    }))
    .filter((g) => g.items.length > 0);
  return (
    <div className="flex flex-col md:flex-row min-h-full bg-white">
      <nav aria-label="Settings" className="w-full md:w-60 shrink-0 border-b md:border-b-0 md:border-r border-slate-200 py-4">
        <div className="px-3 pb-3">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search settings..."
            aria-label="Search settings"
            className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-sm text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:outline-none"
          />
        </div>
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
