/** The grid's icons, one per box of SETTINGS_SPEC Part J. Names and descriptions come
 * from the server (`GET /companies/me/settings` → `boxes`); only the picture is here. */
export const BOX_ICONS: Record<string, string> = {
  organization: "🏢",
  people: "👥",
  onboarding: "🧭",
  offboarding: "🚪",
  attendance: "🕘",
  shift: "🔁",
  leave: "🌴",
  timesheet: "⏱️",
  projects: "📁",
  payroll: "💰",
  payroll_documents: "🧾",
  performance: "📈",
  calendar: "📅",
  assets: "💻",
  approvals: "✅",
  notifications: "🔔",
  documents: "📄",
  chat: "💬",
  security: "🔒",
  data: "🗄️",
  support: "🛟",
};

export const boxPath = (box: string, page?: string) =>
  page ? `/settings/box/${box}/${page}` : `/settings/box/${box}`;

export const TIMESHEET_SETTINGS_KEYS = [
  "timesheet.entry_frequency",
  "timesheet.min_granularity_minutes",
  "timesheet.max_hours_per_day",
  "timesheet.max_hours_per_week",
  "timesheet.allow_future_dates",
  "timesheet.edit_lookback_days",
  "timesheet.mandatory_description",
  "timesheet.timer_idle_limit_minutes",
  "timesheet.second_start_behavior",
  "timesheet.approval_chain",
  "timesheet.approval_escalation_days",
  "timesheet.billable_by_default",
  "timesheet.overtime_from_timesheet",
  "timesheet.utilization_optimal_min_pct",
  "timesheet.utilization_optimal_max_pct",
  "timesheet.reminder_schedule",
  "timesheet.auto_lock_after_days",
] as const;
