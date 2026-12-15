import { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { listAttendance, listHolidays } from "../../time_leave/api";
import { useAuth } from "../../../app/auth-context";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function HomeCalendarView() {
  const { user } = useAuth();
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState(today.getMonth()); // 0-indexed

  const attendanceQuery = useQuery({
    queryKey: ["home_calendar_attendance", year, month],
    queryFn: () => listAttendance({ page: 1, limit: 100 }),
  });

  const holidaysQuery = useQuery({
    queryKey: ["home_calendar_holidays", year],
    queryFn: () => listHolidays(),
  });

  const hireDateRaw = (user?.employee as { hire_date?: string } | undefined)?.hire_date;
  const hireDate = hireDateRaw ? new Date(hireDateRaw) : null;

  const { daysInMonth, firstDayOfWeek } = useMemo(() => {
    const first = new Date(year, month, 1);
    const last = new Date(year, month + 1, 0);
    return {
      daysInMonth: last.getDate(),
      firstDayOfWeek: first.getDay(),
    };
  }, [year, month]);

  const holidayMap = useMemo(() => {
    const map = new Map<string, string>();
    const items = holidaysQuery.data ?? [];
    for (const h of items) {
      if (h.date) map.set(h.date.slice(0, 10), h.name);
    }
    return map;
  }, [holidaysQuery.data]);

  const attendanceMap = useMemo(() => {
    const map = new Map<string, string>();
    const items = attendanceQuery.data?.items ?? [];
    for (const a of items) {
      const d = (a.date || a.check_in || "").slice(0, 10);
      if (d) map.set(d, a.status || "present");
    }
    return map;
  }, [attendanceQuery.data]);

  const prevMonth = () => {
    if (month === 0) {
      setMonth(11);
      setYear((y) => y - 1);
    } else {
      setMonth((m) => m - 1);
    }
  };

  const nextMonth = () => {
    if (month === 11) {
      setMonth(0);
      setYear((y) => y + 1);
    } else {
      setMonth((m) => m + 1);
    }
  };

  const monthLabel = new Date(year, month, 1).toLocaleString("en-US", {
    month: "long",
    year: "numeric",
  });

  const cells: Array<{ day: number | null; dateStr?: string }> = [];
  for (let i = 0; i < firstDayOfWeek; i++) cells.push({ day: null });
  for (let d = 1; d <= daysInMonth; d++) {
    const mm = String(month + 1).padStart(2, "0");
    const dd = String(d).padStart(2, "0");
    cells.push({ day: d, dateStr: `${year}-${mm}-${dd}` });
  }

  return (
    <div className="card" style={{ padding: "1.25rem", borderRadius: "12px", border: "1px solid #e2e8f0", background: "#ffffff" }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "0.75rem", marginBottom: "1rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <button type="button" onClick={prevMonth} className="btn btn-sm btn-secondary">←</button>
          <h3 style={{ margin: 0, fontSize: "1.05rem", fontWeight: 700, color: "#0f172a", minWidth: "150px", textAlign: "center" }}>
            {monthLabel}
          </h3>
          <button type="button" onClick={nextMonth} className="btn btn-sm btn-secondary">→</button>
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", fontSize: "0.75rem", fontWeight: 600 }}>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "4px", color: "#059669" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: "#dcfce7", border: "1px solid #16a34a" }} /> Present
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "4px", color: "#dc2626" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: "#fee2e2", border: "1px solid #ef4444" }} /> Absent
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "4px", color: "#d97706" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: "#fef3c7", border: "1px solid #f59e0b" }} /> Half Day
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "4px", color: "#7c3aed" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: "#ede9fe", border: "1px solid #8b5cf6" }} /> On Leave
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: "4px", color: "#2563eb" }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: "#dbeafe", border: "1px solid #3b82f6" }} /> Holiday
          </span>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: "6px" }}>
        {WEEKDAYS.map((wd) => (
          <div key={wd} style={{ textAlign: "center", fontSize: "0.75rem", fontWeight: 700, color: "#64748b", padding: "0.35rem 0" }}>
            {wd}
          </div>
        ))}

        {cells.map((cell, idx) => {
          if (!cell.day || !cell.dateStr) {
            return <div key={`empty-${idx}`} style={{ minHeight: "74px", borderRadius: "8px", background: "#f8fafc" }} />;
          }

          const cellDate = new Date(cell.dateStr);
          const todayStr = today.toISOString().slice(0, 10);
          const isFuture = cell.dateStr > todayStr;
          const beforeJoining = hireDate ? cellDate < hireDate : false;
          const holidayName = holidayMap.get(cell.dateStr);
          const status = attendanceMap.get(cell.dateStr);
          const isExempt = user?.role === "owner";

          let bg = "#ffffff";
          let border = "#e2e8f0";
          let badgeText = "";
          let badgeColor = "#64748b";

          if (beforeJoining) {
            bg = "#f8fafc";
            badgeText = "";
          } else if (holidayName) {
            bg = "#eff6ff";
            border = "#93c5fd";
            badgeText = holidayName;
            badgeColor = "#1d4ed8";
          } else if (status === "present") {
            bg = "#f0fdf4";
            border = "#86efac";
            badgeText = "Present";
            badgeColor = "#15803d";
          } else if (status === "half_day") {
            bg = "#fffbeb";
            border = "#fcd34d";
            badgeText = "Half Day";
            badgeColor = "#b45309";
          } else if (status === "on_leave" || status === "leave") {
            bg = "#f5f3ff";
            border = "#c4b5fd";
            badgeText = "On Leave";
            badgeColor = "#6d28d9";
          } else if (status === "absent") {
            bg = "#fef2f2";
            border = "#fca5a5";
            badgeText = "Absent";
            badgeColor = "#b91c1c";
          } else if (isFuture) {
            bg = "#f8fafc";
            badgeText = "Upcoming";
            badgeColor = "#94a3b8";
          } else if (isExempt) {
            bg = "#f8fafc";
            badgeText = "Exempt";
            badgeColor = "#64748b";
          }

          return (
            <div
              key={cell.dateStr}
              style={{
                minHeight: "74px",
                padding: "0.45rem",
                borderRadius: "8px",
                background: bg,
                border: `1px solid ${border}`,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
              }}
            >
              <span style={{ fontSize: "0.78rem", fontWeight: 700, color: "#0f172a" }}>{cell.day}</span>
              {badgeText && (
                <span style={{ fontSize: "0.68rem", fontWeight: 600, color: badgeColor, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {badgeText}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
