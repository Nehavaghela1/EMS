import type { CompanySetting, SettingValue } from "../../identity/api";
import { formatDate, formatDateTime } from "../../../shared/utils/date";

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

/** Names for stored choice values. A setting's own `choice_labels` (from the server)
 * win over these; these cover the multi-choice lists and older screens. */
export const CHOICE_LABELS: Record<string, string> = {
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
  address: "Address",
  emergency_contact: "Emergency contact",
  photo: "Photo",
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

type Labelled = Pick<CompanySetting, "key" | "type"> & { choice_labels?: Record<string, string> };

export function choiceLabel(setting: Labelled, value: string): string {
  return setting.choice_labels?.[value] ?? CHOICE_LABELS[value] ?? value;
}

/** How a stored value reads on screen. Empty text and dates read as "Not set". */
export function valueLabel(setting: Labelled, value: SettingValue | null | undefined): string {
  if (value === null || value === undefined) return "Not set";
  if (setting.type === "boolean") return value ? "Yes" : "No";
  if (setting.type === "weekdays" && Array.isArray(value)) {
    return value.length ? (value as number[]).map((d) => WEEKDAYS[d - 1] ?? String(d)).join(", ") : "None";
  }
  if (setting.type === "choices" && Array.isArray(value)) {
    return value.length ? value.map((v) => choiceLabel(setting, String(v))).join(", ") : "None";
  }
  if (setting.key === "leave.year_start_month" && typeof value === "number") return MONTHS[value - 1] ?? String(value);
  if (setting.type === "date") return value ? formatDate(String(value)) : "Not set";
  if (setting.type === "text" && value === "") return "Not set";
  if (setting.type === "choice") return choiceLabel(setting, String(value));
  return String(value);
}

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function changedOn(at: string | null | undefined): string {
  return at ? formatDateTime(at) : "";
}

export const SCOPE_NAMES: Record<string, string> = {
  employee: "Person",
  group: "Group",
  department: "Department",
  location: "Location",
  employment_type: "Employment type",
  company: "Company value",
  override: "Override",
};
