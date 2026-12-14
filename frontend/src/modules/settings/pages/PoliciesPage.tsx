import { useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { AttendancePoliciesTab } from "../components/AttendancePoliciesTab";
import { WorkCalendarsTab } from "../components/WorkCalendarsTab";

/** Policies (phase 7, package 7.4): attendance policies and work calendars. Leave types
 * moved to their own screen under Settings → Leave (work prompt 23). */

const TABS = [
  { id: "attendance", label: "Attendance" },
  { id: "calendar", label: "Calendar" },
] as const;

type TabId = (typeof TABS)[number]["id"];

export function PoliciesPage() {
  const [tab, setTab] = useState<TabId>("attendance");
  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader title="Policies" />
        <div role="tablist" aria-label="Policies" className="px-8 flex gap-6">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => setTab(t.id)}
              className={`py-2 text-sm border-b-2 ${tab === t.id ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-600"}`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" className="px-8 py-6 flex-1 overflow-auto max-w-5xl">
        {tab === "attendance" && <AttendancePoliciesTab />}
        {tab === "calendar" && <WorkCalendarsTab />}
      </div>
    </div>
  );
}
