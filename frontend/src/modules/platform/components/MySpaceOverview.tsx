import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../../app/auth-context";
import { TodayAttendanceCard } from "../../time_leave/components/TodayAttendanceCard";
import type { Announcement } from "../api";

interface TabItem {
  id: string;
  label: string;
  enabled: boolean;
  locked?: boolean;
}

const DEFAULT_TABS: TabItem[] = [
  { id: "activities", label: "Activities", enabled: true, locked: true },
  { id: "feeds", label: "Feeds", enabled: true },
  { id: "profile", label: "Profile", enabled: true },
  { id: "approvals", label: "Approvals", enabled: true },
  { id: "leave", label: "Leave", enabled: true },
  { id: "attendance", label: "Attendance", enabled: true },
  { id: "goals", label: "Goals", enabled: true },
];

const TABS_STORAGE_KEY = "ems_myspace_tabs_v1";

function loadTabs(): TabItem[] {
  try {
    const raw = localStorage.getItem(TABS_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as TabItem[];
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch {
    // ignore
  }
  return DEFAULT_TABS;
}

export function MySpaceOverview({ announcements = [] }: { announcements?: Announcement[] }) {
  const { user } = useAuth();
  const [tabs, setTabs] = useState<TabItem[]>(loadTabs);
  const [activeTab, setActiveTab] = useState("activities");
  const [customizeOpen, setCustomizeOpen] = useState(false);

  const toggleTab = (id: string) => {
    const next = tabs.map((t) => (t.id === id && !t.locked ? { ...t, enabled: !t.enabled } : t));
    setTabs(next);
    try {
      localStorage.setItem(TABS_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const visibleTabs = tabs.filter((t) => t.enabled);
  const fullName = user?.employee
    ? `${user.employee.first_name} ${user.employee.last_name || ""}`.trim()
    : user?.email || "User";

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(250px, 290px) 1fr", gap: "1rem", alignItems: "start" }}>
      {/* Left Column: Profile + Check-in + Quick Links */}
      <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
        <div className="card" style={{ padding: "1.1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff", textAlign: "center" }}>
          <div
            style={{
              width: "64px",
              height: "64px",
              borderRadius: "14px",
              margin: "0 auto 0.65rem",
              background: "#e2e8f0",
              color: "#334155",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "1.5rem",
              fontWeight: 700,
              overflow: "hidden",
            }}
          >
            {user?.employee?.avatar_url ? (
              <img src={user.employee.avatar_url} alt={fullName} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
            ) : (
              fullName.charAt(0).toUpperCase()
            )}
          </div>
          <div style={{ fontWeight: 700, fontSize: "0.95rem", color: "#0f172a" }}>
            {user?.employee?.employee_code ? `${user.employee.employee_code} - ` : ""}
            {fullName}
          </div>
          <div style={{ fontSize: "0.78rem", color: "#64748b", marginTop: "2px", marginBottom: "0.85rem" }}>
            {user?.employee?.position || user?.role?.replace("_", " ")}
          </div>
          <TodayAttendanceCard />
        </div>

        <div className="card" style={{ padding: "1rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
            <h4 style={{ margin: 0, fontSize: "0.88rem", fontWeight: 700, color: "#0f172a" }}>Quick Links</h4>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem", fontSize: "0.82rem" }}>
            <Link to="/leaves" style={{ color: "#2563eb", textDecoration: "none", fontWeight: 500 }}>• Apply for Leave</Link>
            <Link to="/attendance" style={{ color: "#2563eb", textDecoration: "none", fontWeight: 500 }}>• View Attendance Logs</Link>
            <Link to="/payroll/payslip" style={{ color: "#2563eb", textDecoration: "none", fontWeight: 500 }}>• Salary & Payslips</Link>
          </div>
        </div>
      </div>

      {/* Right Column: Tabbed Workspace + Customize Tabs */}
      <div className="card" style={{ borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff", position: "relative" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 1rem", borderBottom: "1px solid #e2e8f0" }}>
          <div style={{ display: "flex", gap: "0.25rem", overflowX: "auto" }}>
            {visibleTabs.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                style={{
                  padding: "0.7rem 0.85rem",
                  fontSize: "0.84rem",
                  fontWeight: activeTab === t.id ? 600 : 500,
                  color: activeTab === t.id ? "#2563eb" : "#64748b",
                  background: "transparent",
                  border: "none",
                  borderBottom: activeTab === t.id ? "2px solid #2563eb" : "2px solid transparent",
                  cursor: "pointer",
                  whiteSpace: "nowrap",
                }}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => setCustomizeOpen((prev) => !prev)}
            title="Customize Tabs"
            style={{ background: "none", border: "none", color: "#64748b", cursor: "pointer", padding: "0.4rem", fontSize: "0.85rem" }}
          >
            ⚙
          </button>
        </div>

        {customizeOpen && (
          <div
            style={{
              position: "absolute",
              top: "46px",
              right: "12px",
              width: "240px",
              background: "#ffffff",
              border: "1px solid #e2e8f0",
              borderRadius: "10px",
              boxShadow: "0 12px 28px rgba(15, 23, 42, 0.16)",
              zIndex: 60,
              padding: "0.75rem",
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
              <span style={{ fontWeight: 700, fontSize: "0.84rem", color: "#0f172a" }}>Customize Tabs</span>
              <button type="button" onClick={() => setCustomizeOpen(false)} style={{ background: "none", border: "none", cursor: "pointer", color: "#64748b" }}>✕</button>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
              {tabs.map((t) => (
                <label key={t.id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.8rem", color: "#334155", cursor: t.locked ? "default" : "pointer" }}>
                  <span>{t.label}</span>
                  <input
                    type="checkbox"
                    checked={t.enabled}
                    disabled={t.locked}
                    onChange={() => toggleTab(t.id)}
                    style={{ accentColor: "#2563eb" }}
                  />
                </label>
              ))}
            </div>
          </div>
        )}

        <div style={{ padding: "1.15rem" }}>
          {activeTab === "activities" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              <div style={{ padding: "1rem", borderRadius: "10px", background: "linear-gradient(135deg, #f8fafc, #eff6ff)", border: "1px solid #dbeafe" }}>
                <div style={{ fontWeight: 700, fontSize: "0.95rem", color: "#0f172a" }}>Good Day, {fullName}</div>
                <div style={{ fontSize: "0.82rem", color: "#64748b", marginTop: "2px" }}>Have a productive day!</div>
              </div>
              <div style={{ padding: "0.85rem 1rem", borderRadius: "10px", border: "1px solid #e2e8f0", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: "0.85rem", color: "#0f172a" }}>Work Schedule</div>
                  <div style={{ fontSize: "0.78rem", color: "#64748b" }}>Check your assigned shift & weekly schedule</div>
                </div>
                <Link to="/shifts" className="btn btn-sm btn-secondary">View</Link>
              </div>
              <div style={{ padding: "0.85rem 1rem", borderRadius: "10px", border: "1px solid #e2e8f0" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.6rem" }}>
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
            </div>
          )}
          {activeTab === "feeds" && (
            <p style={{ margin: 0, fontSize: "0.85rem", color: "#64748b" }}>No recent feeds yet.</p>
          )}
          {activeTab === "profile" && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem", fontSize: "0.84rem" }}>
              <div><strong>Email:</strong> {user?.email}</div>
              <div><strong>Role:</strong> {user?.role?.replace("_", " ")}</div>
              <div><Link to="/settings" style={{ color: "#2563eb", fontWeight: 600 }}>Open My Account →</Link></div>
            </div>
          )}
          {activeTab === "approvals" && (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: "0.85rem", color: "#64748b" }}>Review pending approvals in your inbox.</span>
              <Link to="/approvals" className="btn btn-sm btn-primary">Open Approvals</Link>
            </div>
          )}
          {activeTab === "leave" && (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: "0.85rem", color: "#64748b" }}>View your leave balances and requests.</span>
              <Link to="/leaves" className="btn btn-sm btn-primary">Open Leaves</Link>
            </div>
          )}
          {activeTab === "attendance" && (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: "0.85rem", color: "#64748b" }}>View your daily attendance and punches.</span>
              <Link to="/attendance" className="btn btn-sm btn-primary">Open Attendance</Link>
            </div>
          )}
          {activeTab === "goals" && (
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: "0.85rem", color: "#64748b" }}>Track your performance goals.</span>
              <Link to="/performance/goals" className="btn btn-sm btn-primary">Open Goals</Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
