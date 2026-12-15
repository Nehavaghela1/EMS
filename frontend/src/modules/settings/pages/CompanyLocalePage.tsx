import { useEffect, useMemo, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import {
  getCompanySettings,
  getMyCompany,
  getSettingOverrides,
  setSettingOverrides,
  updateCompanySettings,
  updateMyCompany,
  type CompanyResponse,
  type CompanySetting,
  type SettingOverride,
  type SettingValue,
  type UpdateMyCompanyInput,
} from "../../identity/api";

/**
 * Company and locale (phase 2, package 2.3; API Spec 10.2b).
 *
 * The company's name and address (the company profile) and the registry settings
 * that describe how the company works: time zone, date format, name display,
 * weekend days, leave year start and payroll working days basis. A setting the
 * company has not changed shows in grey; a changed one shows its default under it
 * and can be put back. Which settings appear, and which can be changed, comes from
 * the server (each setting asks the permission matrix). One Save, top right.
 */

const SECTIONS: { id: string; title: string; description: string; keys: string[] }[] = [
  {
    id: "locale",
    title: "Locale",
    description: "How times, dates and names are shown for your company.",
    keys: ["locale.timezone", "locale.date_format", "locale.name_display"],
  },
  {
    id: "work_week",
    title: "Work week",
    description: "The days your company does not expect anyone to work.",
    keys: ["attendance.weekend_days"],
  },
  {
    id: "attendance_hours",
    title: "Working hours",
    description: "How a day's worked hours are counted, and what makes a full or half day.",
    keys: [
      "attendance.full_day_hours",
      "attendance.half_day_hours_threshold",
      "attendance.worked_hours_basis",
      "attendance.pay_mode",
    ],
  },
  {
    id: "notice_period",
    title: "Notice periods",
    description: "The default notice period, in days, for new employees at each level.",
    keys: ["hr.notice_period_days_l1", "hr.notice_period_days_l2", "hr.notice_period_days_l3"],
  },
  {
    id: "security",
    title: "Sign-in security",
    description:
      "Required: everyone must use a code from an authenticator app at sign-in; anyone not set up is asked to set it up at their next sign-in. Only the owner can change this.",
    keys: ["security.mfa_policy"],
  },
  {
    id: "leave_year",
    title: "Leave year",
    description: "When leave balances start again each year.",
    keys: ["leave.year_start_month"],
  },
  {
    id: "departments",
    title: "Department rules",
    description:
      "Rules every department follows. Who may create or change departments is set in Roles and permissions (the Departments row).",
    keys: [
      "hr.department_code_required",
      "hr.department_max_depth",
      "hr.department_headcount_limit",
      "hr.department_head_sees_department",
    ],
  },
  {
    id: "holidays",
    title: "Optional holidays",
    description: "How many holidays marked optional each person may take in a year.",
    keys: ["leave.optional_holidays_per_year"],
  },
  {
    id: "payroll",
    title: "Payroll",
    description:
      "How a month's salary is divided when days are unpaid, when it is paid, and the day attendance is counted up to.",
    keys: [
      "payroll.working_days_basis",
      "payroll.raise_round_to",
      "payroll.pay_day_rule",
      "payroll.pay_day_of_month",
      "payroll.attendance_cutoff_day",
    ],
  },
  {
    id: "employee_codes",
    title: "Employee codes",
    description: "Existing employee codes will not change. This applies to new employees only.",
    keys: ["hr.employee_code_prefix", "hr.employee_code_separator", "hr.employee_code_digits"],
  },
  {
    id: "payroll_gate",
    title: "Payroll run checks",
    description: "Before a payroll run: what blocks it, what only warns, and what is not checked.",
    keys: [
      "payroll.gate_pending_leaves",
      "payroll.gate_pending_regularizations",
      "payroll.gate_attendance_not_settled",
      "payroll.gate_unresolved_attendance",
      "payroll.gate_pending_reimbursements",
      "payroll.gate_exits_without_fnf",
      "payroll.gate_missing_salary",
      "payroll.gate_auto_lines",
      "payroll.lop_correction_months",
    ],
  },
  {
    id: "payroll_portal",
    title: "Employee payroll portal",
    description:
      "What employees see on their payslips page: a notice banner, who to contact about pay, and which letters they can download themselves.",
    keys: [
      "payroll.portal_documents",
      "payroll.portal_banner_message",
      "payroll.portal_banner_until",
      "payroll.portal_contact_name",
      "payroll.portal_contact_email",
    ],
  },
  {
    id: "exit",
    title: "Exit reasons",
    description: "The reasons offered when someone resigns or is terminated, for attrition reports.",
    keys: ["hr.exit_reasons", "hr.exit_reason_required"],
  },
  {
    id: "profile_changes",
    title: "Profile changes",
    description: "Which details employees must ask approval to change.",
    keys: ["hr.profile_fields_needing_approval"],
  },
];

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const CHOICE_LABELS: Record<string, string> = {
  last_working_day: "Last working day of the month",
  last_day: "Last day of the month",
  day_of_next_month: "A set day of the next month",
  first_last: "First name, then last name",
  optional: "Optional (each person chooses)",
  required: "Required for everyone",
  intervals: "Sum of each check-in to check-out",
  span: "First check-in to last check-out",
  fixed: "Fixed monthly salary",
  hourly_prorata: "Paid by hours worked",
  last_first: "Last name, then first name",
  calendar_days: "Calendar days in the month",
  working_days: "Working days in the month",
  fixed_30: "Fixed 30 days",
  "-": "Hyphen (HR-0001)",
  "/": "Slash (HR/0001)",
  _: "Underscore (HR_0001)",
  none: "Nothing (HR0001)",
  first_name: "First name",
  last_name: "Last name",
  personal_email: "Personal email",
  phone: "Phone",
  gender: "Gender",
  better_opportunity: "Better job opportunity",
  compensation: "Pay and benefits",
  career_growth: "Career growth",
  relocation: "Relocation",
  higher_studies: "Higher studies",
  personal_family: "Personal or family reasons",
  health: "Health",
  work_environment: "Work environment",
  manager_relationship: "Relationship with manager",
  retirement: "Retirement",
  other_voluntary: "Other (resignation)",
  performance: "Performance",
  misconduct: "Misconduct",
  redundancy: "Redundancy or restructuring",
  contract_end: "End of contract",
  absconding: "Absconding",
  other_involuntary: "Other (termination)",
  salary_certificate: "Salary certificate",
  revision_letter: "Salary revision letters",
  bonus_letter: "Bonus letters",
  block: "Block the run",
  warn: "Warn only",
  off: "Do not check",
};

const PROFILE_FIELDS: { key: keyof UpdateMyCompanyInput & keyof CompanyResponse; label: string }[] = [
  { key: "name", label: "Company name" },
  { key: "address", label: "Address" },
  { key: "city", label: "City" },
  { key: "state", label: "State" },
  { key: "pincode", label: "PIN code" },
];

function shown(setting: CompanySetting, value: SettingValue): string {
  if (setting.type === "choices" && Array.isArray(value)) {
    return value.length ? value.map((v) => CHOICE_LABELS[String(v)] ?? String(v)).join(", ") : "None";
  }
  if (setting.type === "weekdays" && Array.isArray(value)) {
    return (value as number[]).map((d) => DAYS[d - 1]).join(", ");
  }
  if (setting.key === "leave.year_start_month" && typeof value === "number") return MONTHS[value - 1];
  return CHOICE_LABELS[String(value)] ?? String(value);
}

function same(a: SettingValue, b: SettingValue): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/**
 * 10.1: the same settings form serves every module page under Settings. A page names
 * the sections it shows (ids from SECTIONS); the company profile block shows only where
 * asked. Without props it is the full "Company and locale" page.
 */
export function CompanyLocalePage({
  title = "Company and locale",
  sections,
  showProfile = true,
}: { title?: string; sections?: string[]; showProfile?: boolean } = {}) {
  const shownSections = sections ? SECTIONS.filter((s) => sections.includes(s.id)) : SECTIONS;
  const [company, setCompany] = useState<CompanyResponse | null>(null);
  const [settings, setSettings] = useState<CompanySetting[] | null>(null);
  const [profileDraft, setProfileDraft] = useState<UpdateMyCompanyInput>({});
  const [draft, setDraft] = useState<Record<string, SettingValue | null>>({});
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [drawerSetting, setDrawerSetting] = useState<CompanySetting | null>(null);
  const [overrides, setOverrides] = useState<SettingOverride[]>([]);
  const [overridesLoading, setOverridesLoading] = useState(false);
  const [overridesSaving, setOverridesSaving] = useState(false);
  const [overridesError, setOverridesError] = useState<string | null>(null);

  useEffect(() => {
    if (!drawerSetting) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerSetting(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drawerSetting]);

  async function openOverrides(setting: CompanySetting) {
    setDrawerSetting(setting);
    setOverridesError(null);
    setOverridesLoading(true);
    try {
      const list = await getSettingOverrides(setting.key);
      setOverrides(list);
    } catch (e) {
      setOverridesError(parseApiError(e).message);
    } finally {
      setOverridesLoading(false);
    }
  }

  async function saveOverrides() {
    if (!drawerSetting) return;
    setOverridesSaving(true);
    setOverridesError(null);
    try {
      const saved = await setSettingOverrides(drawerSetting.key, overrides);
      setSettings((prev) =>
        prev
          ? prev.map((s) =>
              s.key === drawerSetting.key ? { ...s, override_count: saved.length } : s,
            )
          : prev,
      );
      setDrawerSetting(null);
    } catch (e) {
      setOverridesError(parseApiError(e).message);
    } finally {
      setOverridesSaving(false);
    }
  }

  useEffect(() => {
    Promise.all([getMyCompany(), getCompanySettings()])
      .then(([c, s]) => {
        setCompany(c);
        setSettings(s);
      })
      .catch((err: unknown) => setError(parseApiError(err).message));
  }, []);

  const byKey = useMemo(() => new Map((settings ?? []).map((s) => [s.key, s])), [settings]);
  // The profile and the locale settings share one permission (company profile).
  const profileEditable = showProfile && (byKey.get("locale.timezone")?.editable ?? false);
  const shownKeys = new Set(shownSections.flatMap((s) => s.keys));
  const anyEditable = profileEditable || (settings ?? []).some((s) => shownKeys.has(s.key) && s.editable);
  const changeCount = Object.keys(draft).length + Object.keys(profileDraft).length;

  function effective(key: string): SettingValue | undefined {
    const setting = byKey.get(key);
    if (!setting) return undefined;
    if (key in draft) return draft[key] === null ? setting.default : (draft[key] as SettingValue);
    return setting.value;
  }

  function exampleCode(): string {
    const prefix = String(effective("hr.employee_code_prefix") ?? "") || company?.code || "";
    const sep = String(effective("hr.employee_code_separator") ?? "-");
    const digits = Number(effective("hr.employee_code_digits") ?? 4);
    return `${prefix}${sep === "none" ? "" : sep}${"1".padStart(digits, "0")}`;
  }

  function setValue(setting: CompanySetting, value: SettingValue | null) {
    setSaved(false);
    setDraft((d) => {
      const copy = { ...d };
      const target = value === null ? setting.default : value;
      if (same(target, setting.value) && (value !== null || !setting.is_overridden)) delete copy[setting.key];
      else copy[setting.key] = value;
      return copy;
    });
  }

  function setProfile(key: keyof UpdateMyCompanyInput, value: string) {
    setSaved(false);
    setProfileDraft((d) => {
      const copy = { ...d };
      if (company && (company[key as keyof CompanyResponse] ?? "") === value) delete copy[key];
      else (copy as Record<string, string>)[key] = value;
      return copy;
    });
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      if (Object.keys(profileDraft).length) setCompany(await updateMyCompany(profileDraft));
      if (Object.keys(draft).length) setSettings(await updateCompanySettings(draft));
      setProfileDraft({});
      setDraft({});
      setSaved(true);
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setSaving(false);
    }
  }

  function control(setting: CompanySetting) {
    const pending = setting.key in draft;
    const raw = pending ? draft[setting.key] : setting.value;
    const value = raw === null ? setting.default : raw;
    const tone = setting.is_overridden || pending ? "text-slate-900" : "text-slate-400";
    const id = `setting-${setting.key}`;
    if (!setting.editable) {
      return (
        <span id={id} className={`text-sm ${tone}`}>
          {shown(setting, value)}
        </span>
      );
    }
    if (setting.type === "boolean") {
      const checked = Boolean(value);
      return (
        <button
          id={id}
          type="button"
          role="switch"
          aria-checked={checked}
          aria-label={setting.label}
          onClick={() => setValue(setting, !checked)}
          className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 ${
            checked ? "bg-indigo-600" : "bg-slate-200"
          }`}
        >
          <span
            className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out ${
              checked ? "translate-x-5" : "translate-x-0"
            }`}
          />
        </button>
      );
    }
    if (setting.type === "choices" && Array.isArray(value)) {
      const picked = value as string[];
      return (
        <fieldset
          className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 rounded-lg border border-slate-200 bg-slate-50/60 p-3"
          aria-label={setting.label}
        >
          {setting.choices.map((c) => (
            <label
              key={c}
              className={`text-sm flex items-center gap-2 cursor-pointer select-none ${tone}`}
            >
              <input
                type="checkbox"
                checked={picked.includes(c)}
                onChange={(e) =>
                  setValue(
                    setting,
                    setting.choices.filter((x) => (x === c ? e.target.checked : picked.includes(x))),
                  )
                }
              />
              {CHOICE_LABELS[c] ?? c}
            </label>
          ))}
        </fieldset>
      );
    }
    if (setting.type === "weekdays" && Array.isArray(value)) {
      const days = value as number[];
      return (
        <fieldset className="flex flex-wrap gap-3" aria-label={setting.label}>
          {DAYS.map((day, i) => (
            <label key={day} className={`text-sm flex items-center gap-1 ${tone}`}>
              <input
                type="checkbox"
                checked={days.includes(i + 1)}
                onChange={(e) =>
                  setValue(
                    setting,
                    e.target.checked ? [...days, i + 1].sort((a, b) => a - b) : days.filter((d) => d !== i + 1),
                  )
                }
              />
              {day}
            </label>
          ))}
        </fieldset>
      );
    }
    if (setting.key === "leave.year_start_month") {
      return (
        <select
          id={id}
          value={String(value)}
          onChange={(e) => setValue(setting, Number(e.target.value))}
          className={`border border-slate-300 rounded px-2 py-1 text-sm ${tone}`}
        >
          {MONTHS.map((m, i) => (
            <option key={m} value={i + 1}>
              {m}
            </option>
          ))}
        </select>
      );
    }
    if (setting.type === "date") {
      return (
        <input
          id={id}
          type="date"
          value={String(value)}
          onChange={(e) => setValue(setting, e.target.value)}
          className={`border border-slate-300 rounded px-2 py-1 text-sm ${tone}`}
        />
      );
    }
    if (setting.type === "choice") {
      return (
        <select
          id={id}
          value={String(value)}
          onChange={(e) => setValue(setting, e.target.value)}
          className={`border border-slate-300 rounded px-2 py-1 text-sm ${tone}`}
        >
          {setting.choices.map((c) => (
            <option key={c} value={c}>
              {CHOICE_LABELS[c] ?? c}
            </option>
          ))}
        </select>
      );
    }
    return (
      <input
        id={id}
        type="text"
        value={String(value)}
        onChange={(e) => setValue(setting, e.target.value)}
        className={`border border-slate-300 rounded px-2 py-1 text-sm w-64 ${tone}`}
      />
    );
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title={title}
          action={
            anyEditable ? (
              <button
                type="button"
                onClick={save}
                disabled={changeCount === 0 || saving}
                className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md hover:bg-indigo-700 disabled:opacity-50"
              >
                {saving ? "Saving…" : changeCount ? `Save ${changeCount} change${changeCount > 1 ? "s" : ""}` : "Save"}
              </button>
            ) : undefined
          }
        />
      </div>

      <div className="px-8 py-6 flex-1 overflow-auto max-w-4xl">
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {saved && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            Settings saved.
          </p>
        )}
        {!company || !settings ? (
          !error && <p className="text-slate-400">Loading settings…</p>
        ) : (
          <>
            {showProfile && (
            <section aria-labelledby="section-company" className="mb-8">
              <h2 id="section-company" className="text-base font-semibold text-slate-900">
                Company
              </h2>
              <p className="text-sm text-slate-500 mb-3">Your company's name and address.</p>
              {PROFILE_FIELDS.map(({ key, label }) => {
                const value = key in profileDraft ? (profileDraft[key] ?? "") : (company[key] ?? "");
                return (
                  <div key={key} className="grid grid-cols-3 gap-4 py-2 border-b border-slate-200 items-center">
                    <label htmlFor={`profile-${key}`} className="text-sm text-slate-800">
                      {label}
                    </label>
                    <div className="col-span-2">
                      {profileEditable ? (
                        <input
                          id={`profile-${key}`}
                          type="text"
                          value={String(value)}
                          onChange={(e) => setProfile(key, e.target.value)}
                          className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
                        />
                      ) : (
                        <span id={`profile-${key}`} className="text-sm text-slate-900">
                          {String(value) || "—"}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
            </section>
            )}

            {shownSections.map((section) => {
              const items = section.keys.map((k) => byKey.get(k)).filter((s): s is CompanySetting => !!s);
              if (items.length === 0) return null;
              return (
                <section key={section.id} aria-labelledby={`section-${section.id}`} className="mb-6 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                  <h2 id={`section-${section.id}`} className="text-base font-semibold text-slate-900">
                    {section.title}
                  </h2>
                  <p className="text-sm text-slate-500 mb-3">{section.description}</p>
                  {section.id === "employee_codes" && (
                    <p className="text-sm text-slate-700 mb-3">Example: {exampleCode()}</p>
                  )}
                  {items.map((setting) => {
                    const pendingReset = draft[setting.key] === null;
                    return (
                      <div
                        key={setting.key}
                        className="grid grid-cols-3 gap-4 py-2 border-b border-slate-200 items-start"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <label htmlFor={`setting-${setting.key}`} className="text-sm text-slate-800">
                              {setting.label}
                            </label>
                            {setting.is_default !== false && !setting.is_overridden ? (
                              <span className="inline-flex items-center rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                                Default
                              </span>
                            ) : (
                              <span className="inline-flex items-center rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                                Changed
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-500">{setting.description}</p>
                        </div>
                        <div className="col-span-2">
                          {control(setting)}
                          {setting.is_overridden && !pendingReset && (
                            <div className="text-xs text-slate-400 mt-1">
                              Default: {shown(setting, setting.default)}
                              {setting.editable && (
                                <button
                                  type="button"
                                  onClick={() => setValue(setting, null)}
                                  className="ml-2 text-indigo-600 hover:underline"
                                >
                                  Use default
                                </button>
                              )}
                            </div>
                          )}
                          {setting.overridable && setting.editable && (
                            <div className="mt-1">
                              <button
                                type="button"
                                onClick={() => openOverrides(setting)}
                                className="text-xs text-indigo-600 hover:underline"
                              >
                                Different for some people ({setting.override_count ?? 0})
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </section>
              );
            })}
          </>
        )}
      </div>
      {drawerSetting && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/30"
          onClick={() => setDrawerSetting(null)}
          role="dialog"
          aria-modal="true"
          aria-label={`Overrides for ${drawerSetting.label}`}
        >
          <div
            className="w-full max-w-lg bg-white h-full shadow-xl flex flex-col p-6 overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b border-slate-200 pb-3 mb-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {drawerSetting.label} — Specific policies
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Override this setting for specific employees, departments, locations, groups, or employment types. Press Esc to close.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDrawerSetting(null)}
                className="text-slate-400 hover:text-slate-600 text-sm px-2 py-1"
                aria-label="Close"
              >
                ✕
              </button>
            </div>

            {overridesError && (
              <div className="mb-3 rounded bg-red-50 px-3 py-2 text-xs text-red-700">
                {overridesError}
              </div>
            )}

            {overridesLoading ? (
              <p className="text-sm text-slate-500">Loading overrides…</p>
            ) : (
              <div className="space-y-3 flex-1">
                {overrides.length === 0 && (
                  <p className="text-sm text-slate-500">
                    No specific overrides yet. Everyone uses the company setting.
                  </p>
                )}
                {overrides.map((ov, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center border border-slate-200 rounded-md p-2.5"
                  >
                    <select
                      aria-label="Applies to"
                      value={ov.scope_type}
                      onChange={(e) => {
                        const next = [...overrides];
                        next[idx] = {
                          ...ov,
                          scope_type: e.target.value as SettingOverride["scope_type"],
                        };
                        setOverrides(next);
                      }}
                      className="sm:col-span-4 rounded border border-slate-300 px-2 py-1.5 text-xs"
                    >
                      <option value="employee">Employee</option>
                      <option value="employment_type">Employment type</option>
                      <option value="department">Department</option>
                      <option value="location">Location</option>
                      <option value="group">Group</option>
                    </select>
                    <input
                      type="text"
                      aria-label="Target ID or value"
                      placeholder="ID or type"
                      value={ov.scope_value}
                      onChange={(e) => {
                        const next = [...overrides];
                        next[idx] = { ...ov, scope_value: e.target.value };
                        setOverrides(next);
                      }}
                      className="sm:col-span-4 rounded border border-slate-300 px-2 py-1.5 text-xs"
                    />
                    <input
                      type="text"
                      aria-label="Override value"
                      value={String(ov.value ?? "")}
                      onChange={(e) => {
                        const next = [...overrides];
                        next[idx] = { ...ov, value: e.target.value };
                        setOverrides(next);
                      }}
                      className="sm:col-span-3 rounded border border-slate-300 px-2 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => setOverrides(overrides.filter((_, i) => i !== idx))}
                      className="sm:col-span-1 text-xs text-red-600 hover:underline"
                      aria-label="Remove override"
                    >
                      Remove
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  onClick={() =>
                    setOverrides([
                      ...overrides,
                      {
                        scope_type: "department",
                        scope_value: "",
                        value: drawerSetting.value,
                      },
                    ])
                  }
                  className="text-xs font-medium text-indigo-600 hover:underline"
                >
                  + Add override
                </button>
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-200 pt-4 mt-4">
              <button
                type="button"
                onClick={() => setDrawerSetting(null)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={overridesSaving}
                onClick={saveOverrides}
                className="rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {overridesSaving ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
