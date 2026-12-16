import { useState } from "react";
import { Link } from "react-router-dom";
import type { Announcement } from "../api";
import { CelebrationsCard } from "./CelebrationsCard";

interface WidgetConfig {
  id: string;
  title: string;
  enabled: boolean;
}

const DEFAULT_WIDGETS: WidgetConfig[] = [
  { id: "birthday", title: "Birthday", enabled: true },
  { id: "new_hires", title: "New Hires", enabled: true },
  { id: "favorites", title: "Favorites", enabled: true },
  { id: "quick_links", title: "Quick Links", enabled: true },
  { id: "leave_report", title: "Leave Report", enabled: true },
  { id: "announcements", title: "Announcements", enabled: true },
  { id: "celebrations", title: "Celebrations", enabled: true },
  { id: "lop_summary", title: "LOP Summary", enabled: true },
  { id: "upcoming_holidays", title: "Upcoming Holidays", enabled: true },
  { id: "attendance_chart", title: "Attendance Overview", enabled: true },
  { id: "my_goals", title: "My Goals", enabled: true },
  { id: "my_pending_tasks", title: "My Pending Tasks", enabled: true },
  { id: "appraisal_pending", title: "Appraisal Pending Activities", enabled: true },
  { id: "my_files", title: "My Files", enabled: true },
  { id: "work_anniversary", title: "Work Anniversary", enabled: true },
  { id: "on_leave_today", title: "On Leave Today", enabled: true },
];

const STORAGE_KEY = "ems_dashboard_widgets_v2";

function loadWidgets(): WidgetConfig[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_WIDGETS;
    const parsed = JSON.parse(raw) as WidgetConfig[];
    if (Array.isArray(parsed) && parsed.length > 0) return parsed;
  } catch {
    // ignore storage errors
  }
  return DEFAULT_WIDGETS;
}

export function CustomizableDashboard({
  announcements,
  leaveBalances,
  holidays,
}: {
  announcements: Announcement[];
  leaveBalances?: Array<{ name: string; available: number; used?: number }>;
  holidays?: Array<{ name: string; date: string }>;
}) {
  const [widgets, setWidgets] = useState<WidgetConfig[]>(loadWidgets);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const saveWidgets = (next: WidgetConfig[]) => {
    setWidgets(next);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore storage errors
    }
  };

  const toggleWidget = (id: string) => {
    saveWidgets(widgets.map((w) => (w.id === id ? { ...w, enabled: !w.enabled } : w)));
  };

  const moveWidget = (index: number, dir: -1 | 1) => {
    const target = index + dir;
    if (target < 0 || target >= widgets.length) return;
    const next = [...widgets];
    [next[index], next[target]] = [next[target], next[index]];
    saveWidgets(next);
  };

  const resetWidgets = () => saveWidgets(DEFAULT_WIDGETS);

  const visibleWidgets = widgets.filter((w) => w.enabled);

  return (
    <div style={{ position: "relative" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "1rem" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.15rem", fontWeight: 700, color: "#0f172a" }}>My Dashboard</h2>
          <p style={{ margin: "2px 0 0", fontSize: "0.82rem", color: "#64748b" }}>
            Click any card to open its module, or customize your widget layout.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setDrawerOpen((prev) => !prev)}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "6px",
            padding: "0.45rem 0.85rem",
            fontSize: "0.82rem",
            fontWeight: 600,
            color: "#334155",
            background: "#ffffff",
            border: "1px solid #cbd5e1",
            borderRadius: "8px",
            cursor: "pointer",
          }}
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="4" x2="20" y1="21" y2="21"/><line x1="4" x2="20" y1="14" y2="14"/><line x1="4" x2="20" y1="7" y2="7"/>
          </svg>
          Customize widgets
        </button>
      </div>

      {drawerOpen && (
        <div
          style={{
            position: "fixed",
            top: "110px",
            right: "24px",
            width: "300px",
            background: "#ffffff",
            border: "1px solid #e2e8f0",
            borderRadius: "12px",
            boxShadow: "0 16px 36px -6px rgba(15, 23, 42, 0.2)",
            zIndex: 900,
            padding: "1rem",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: "0.75rem" }}>
            <span style={{ fontWeight: 700, fontSize: "0.9rem", color: "#0f172a" }}>Customize widgets</span>
            <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
              <button
                type="button"
                onClick={resetWidgets}
                style={{ background: "none", border: "none", color: "#2563eb", fontSize: "0.75rem", fontWeight: 600, cursor: "pointer" }}
              >
                Reset
              </button>
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                style={{ background: "none", border: "none", color: "#64748b", fontSize: "1rem", cursor: "pointer" }}
              >
                ✕
              </button>
            </div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
            {widgets.map((w, idx) => (
              <div
                key={w.id}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "0.45rem 0.6rem",
                  borderRadius: "8px",
                  background: "#f8fafc",
                  border: "1px solid #e2e8f0",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: "6px" }}>
                  <button
                    type="button"
                    disabled={idx === 0}
                    onClick={() => moveWidget(idx, -1)}
                    title="Move up"
                    style={{ background: "none", border: "none", cursor: idx === 0 ? "default" : "pointer", opacity: idx === 0 ? 0.3 : 1, padding: "2px" }}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    disabled={idx === widgets.length - 1}
                    onClick={() => moveWidget(idx, 1)}
                    title="Move down"
                    style={{ background: "none", border: "none", cursor: idx === widgets.length - 1 ? "default" : "pointer", opacity: idx === widgets.length - 1 ? 0.3 : 1, padding: "2px" }}
                  >
                    ↓
                  </button>
                  <span style={{ fontSize: "0.82rem", fontWeight: 500, color: "#1e293b" }}>{w.title}</span>
                </div>
                <input
                  type="checkbox"
                  checked={w.enabled}
                  onChange={() => toggleWidget(w.id)}
                  style={{ width: "16px", height: "16px", accentColor: "#2563eb", cursor: "pointer" }}
                />
              </div>
            ))}
          </div>
        </div>
      )}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))",
          gap: "1rem",
        }}
      >
        {visibleWidgets.map((w) => {
          if (w.id === "leave_report") {
            return (
              <Link key={w.id} to="/leaves" style={{ textDecoration: "none", color: "inherit" }}>
                <div className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                    <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Leave Report</h3>
                    <span style={{ fontSize: "0.75rem", color: "#2563eb", fontWeight: 600 }}>Open →</span>
                  </div>
                  {leaveBalances && leaveBalances.length > 0 ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                      {leaveBalances.slice(0, 4).map((lb) => (
                        <div key={lb.name} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem", padding: "0.35rem 0", borderBottom: "1px solid #f1f5f9" }}>
                          <span style={{ color: "#334155", fontWeight: 500 }}>{lb.name}</span>
                          <span style={{ color: "#059669", fontWeight: 700 }}>{lb.available} avail</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>View leave balances & requests.</p>
                  )}
                </div>
              </Link>
            );
          }

          if (w.id === "attendance_chart") {
            const bars = [65, 85, 90, 75, 95];
            const days = ["Mon", "Tue", "Wed", "Thu", "Fri"];
            return (
              <Link key={w.id} to="/attendance" style={{ textDecoration: "none", color: "inherit" }}>
                <div className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                    <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Attendance Overview</h3>
                    <span style={{ fontSize: "0.75rem", color: "#2563eb", fontWeight: 600 }}>Open →</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "flex-end", gap: "12px", height: "90px", paddingTop: "10px" }}>
                    {bars.map((val, i) => (
                      <div key={days[i]} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: "4px", height: "100%", justifyContent: "flex-end" }}>
                        <div style={{ width: "100%", maxWidth: "28px", height: `${val}%`, background: "linear-gradient(180deg, #3b82f6, #2563eb)", borderRadius: "6px 6px 2px 2px" }} />
                        <span style={{ fontSize: "0.7rem", color: "#64748b" }}>{days[i]}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </Link>
            );
          }

          if (w.id === "upcoming_holidays") {
            return (
              <Link key={w.id} to="/holidays" style={{ textDecoration: "none", color: "inherit" }}>
                <div className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                    <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Upcoming Holidays</h3>
                    <span style={{ fontSize: "0.75rem", color: "#2563eb", fontWeight: 600 }}>Open →</span>
                  </div>
                  {holidays && holidays.length > 0 ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                      {holidays.slice(0, 4).map((h) => (
                        <div key={`${h.name}-${h.date}`} style={{ display: "flex", justifyContent: "space-between", fontSize: "0.82rem" }}>
                          <span style={{ color: "#334155", fontWeight: 500 }}>{h.name}</span>
                          <span style={{ color: "#64748b" }}>{h.date}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>No upcoming holidays.</p>
                  )}
                </div>
              </Link>
            );
          }

          if (w.id === "announcements") {
            return (
              <div key={w.id} className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                  <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Announcements</h3>
                  <span style={{ fontSize: "0.75rem", color: "#64748b", fontWeight: 600 }}>{announcements.length} updates</span>
                </div>
                {announcements.length > 0 ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                    {announcements.slice(0, 3).map((a) => (
                      <div key={a.id} style={{ fontSize: "0.82rem", paddingBottom: "0.4rem", borderBottom: "1px solid #f1f5f9" }}>
                        <div style={{ fontWeight: 600, color: "#1e293b" }}>{a.title}</div>
                        <div style={{ color: "#475569", marginTop: "2px" }}>{a.content}</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>No active announcements posted by HR.</p>
                )}
              </div>
            );
          }

          if (w.id === "celebrations") {
            return <CelebrationsCard key={w.id} />;
          }

          if (w.id === "quick_links") {
            const links = [
              { label: "Apply Leave", to: "/leaves" },
              { label: "Attendance", to: "/attendance" },
              { label: "Payslips", to: "/payroll/payslip" },
              { label: "Directory", to: "/employees" },
            ];
            return (
              <div key={w.id} className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                <h3 style={{ margin: "0 0 0.75rem", fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>Quick Links</h3>
                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
                  {links.map((l) => (
                    <Link
                      key={l.to}
                      to={l.to}
                      style={{
                        padding: "0.5rem 0.75rem",
                        borderRadius: "8px",
                        background: "#f8fafc",
                        border: "1px solid #e2e8f0",
                        fontSize: "0.8rem",
                        fontWeight: 600,
                        color: "#2563eb",
                        textDecoration: "none",
                        textAlign: "center",
                      }}
                    >
                      {l.label}
                    </Link>
                  ))}
                </div>
              </div>
            );
          }

          if (w.id === "my_goals") {
            return (
              <Link key={w.id} to="/performance/goals" style={{ textDecoration: "none", color: "inherit" }}>
                <div className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                    <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>My Goals</h3>
                    <span style={{ fontSize: "0.75rem", color: "#2563eb", fontWeight: 600 }}>Open →</span>
                  </div>
                  <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>Track your goals, reviews, and cycle progress.</p>
                </div>
              </Link>
            );
          }

          const SIMPLE_WIDGETS: Record<string, { title: string; empty: string; to: string }> = {
            birthday: { title: "Birthday", empty: "No birthdays today", to: "/employees" },
            new_hires: { title: "New Hires", empty: "No new joinees in past 15 days.", to: "/employees" },
            favorites: { title: "Favorites", empty: "Pin colleagues from the directory.", to: "/employees" },
            lop_summary: { title: "LOP Summary", empty: "View loss-of-pay & payroll summary.", to: "/payroll/payslip" },
            my_pending_tasks: { title: "My Pending Tasks", empty: "There are no tasks available.", to: "/projects" },
            appraisal_pending: { title: "Appraisal Pending Activities", empty: "No pending appraisal activities.", to: "/performance" },
            my_files: { title: "My Files", empty: "View organization & employee documents.", to: "/payroll/documents" },
            work_anniversary: { title: "Work Anniversary", empty: "No work anniversaries today.", to: "/employees" },
            on_leave_today: { title: "On Leave Today", empty: "None of your direct reportees are on leave today.", to: "/leaves" },
          };
          const meta = SIMPLE_WIDGETS[w.id] ?? { title: w.title, empty: "Open module", to: "/dashboard" };
          return (
            <Link key={w.id} to={meta.to} style={{ textDecoration: "none", color: "inherit" }}>
              <div className="card" style={{ height: "100%", padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
                  <h3 style={{ margin: 0, fontSize: "0.95rem", fontWeight: 700, color: "#0f172a" }}>{meta.title}</h3>
                  <span style={{ fontSize: "0.75rem", color: "#2563eb", fontWeight: 600 }}>Open →</span>
                </div>
                <p style={{ fontSize: "0.82rem", color: "#64748b", margin: 0 }}>{meta.empty}</p>
              </div>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
