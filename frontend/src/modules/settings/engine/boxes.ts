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
