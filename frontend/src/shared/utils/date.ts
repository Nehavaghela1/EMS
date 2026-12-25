/**
 * The company's date format, from `/auth/me` → `locale.date_format` (work prompt 34). The auth
 * context sets it on sign-in; until then, and for a user with no company, it is DD/MM/YYYY.
 */
export type DateFormat = "DD/MM/YYYY" | "MM/DD/YYYY" | "YYYY-MM-DD";
const DATE_FORMATS: readonly DateFormat[] = ["DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD"];
let activeFormat: DateFormat = "DD/MM/YYYY";

export function setDateFormat(format: string | null | undefined): void {
  activeFormat = DATE_FORMATS.find((f) => f === format) ?? "DD/MM/YYYY";
}

function writeDate(dd: string, mm: string, yyyy: string | number): string {
  if (activeFormat === "MM/DD/YYYY") return `${mm}/${dd}/${yyyy}`;
  if (activeFormat === "YYYY-MM-DD") return `${yyyy}-${mm}-${dd}`;
  return `${dd}/${mm}/${yyyy}`;
}

/**
 * Formats any date string or Date object in the company's date format (DD/MM/YYYY by default).
 * Handles ISO strings (YYYY-MM-DD, YYYY-MM-DDTHH:mm:ssZ), Date instances, and timestamp strings.
 * Returns fallback (default "—") if invalid or empty.
 */
export function formatDate(val: string | Date | null | undefined, fallback: string = "—"): string {
  if (!val) return fallback;

  if (typeof val === "string") {
    const trimmed = val.trim();
    if (!trimmed) return fallback;

    // Check if it's already YYYY-MM-DD exactly
    const ymdMatch = /^(\d{4})-(\d{2})-(\d{2})/.exec(trimmed);
    if (ymdMatch) {
      const [, yyyy, mm, dd] = ymdMatch;
      return writeDate(dd, mm, yyyy);
    }
  }

  const d = typeof val === "string" ? new Date(val) : val;
  if (isNaN(d.getTime())) return fallback;

  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();

  return writeDate(dd, mm, yyyy);
}

/**
 * Formats date and time to DD/MM/YYYY, HH:mm
 */
export function formatDateTime(val: string | Date | null | undefined, fallback: string = "—"): string {
  if (!val) return fallback;
  const d = typeof val === "string" ? new Date(val) : val;
  if (isNaN(d.getTime())) return fallback;

  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();
  const hh = String(d.getHours()).padStart(2, "0");
  const min = String(d.getMinutes()).padStart(2, "0");

  return `${writeDate(dd, mm, yyyy)}, ${hh}:${min}`;
}

/**
 * Returns today's date formatted as YYYY-MM-DD
 */
export function todayIso(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/**
 * Package 23: the first day of the week `d` falls in, when the company's weeks start on
 * `isoStart` (`/auth/me` → `locale.week_start_day`, Monday = 1 … Sunday = 7). Local date.
 */
export function weekStartOf(d: Date, isoStart: number = 1): Date {
  const iso = d.getDay() === 0 ? 7 : d.getDay();
  const back = (iso - isoStart + 7) % 7;
  const start = new Date(d.getFullYear(), d.getMonth(), d.getDate() - back);
  return start;
}

/** `d` as YYYY-MM-DD in local time. */
export function isoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
