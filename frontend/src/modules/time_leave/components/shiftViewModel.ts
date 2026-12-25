import type { RosterDay, RosterRow } from "../api";

/**
 * Package 22 (O37): where the server's shifts are drawn. Only geometry lives here; which
 * shift a person works, whether it crosses midnight and every warning come from the
 * server (Rule 13).
 */

export interface TimelineBar {
  key: string;
  date: string;
  label: string;
  /** Hours from the start of the range to the bar's start. */
  offsetHours: number;
  lengthHours: number;
  crossesMidnight: boolean;
  /** "draft" or "pending" when a change waits over this cell. */
  status: "draft" | "pending" | null;
}

function hoursOf(clock: string): number {
  const [h = "0", m = "0"] = clock.split(":");
  return Number(h) + Number(m) / 60;
}

function dayIndex(rangeStart: string, date: string): number {
  return Math.round(
    (Date.parse(`${date}T00:00:00Z`) - Date.parse(`${rangeStart}T00:00:00Z`)) / 86_400_000,
  );
}

/**
 * One bar per rostered day. A night shift (22:00 to 06:00) is ONE bar of 8 hours that
 * runs over the midnight line into the next day's column, never two pieces. A bar that
 * runs past the end of the range is cut at the range's end.
 */
export function timelineBars(row: RosterRow, rangeStart: string, rangeDays: number): TimelineBar[] {
  const total = rangeDays * 24;
  const bars: TimelineBar[] = [];
  for (const day of row.days) {
    if (!day.shift_id || !day.start_time || !day.end_time) continue;
    const start = dayIndex(rangeStart, day.date) * 24 + hoursOf(day.start_time);
    let length = hoursOf(day.end_time) - hoursOf(day.start_time);
    if (day.crosses_midnight) length += 24;
    if (start >= total) continue;
    bars.push({
      key: `${row.employee_id}:${day.date}`,
      date: day.date,
      label: day.shift_name ?? "",
      offsetHours: start,
      lengthHours: Math.min(length, total - start),
      crossesMidnight: day.crosses_midnight,
      status: day.change?.status ?? null,
    });
  }
  return bars;
}

/** The roster's dates, first to last. */
export function rangeDates(from: string, to: string): string[] {
  const out: string[] = [];
  for (let i = 0; i <= dayIndex(from, to); i += 1) {
    const d = new Date(`${from}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + i);
    out.push(d.toISOString().slice(0, 10));
  }
  return out;
}

export function addDaysIso(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** Calendar weeks (Monday first) covering the range; days outside it are null. */
export function calendarWeeks(from: string, to: string): (string | null)[][] {
  const dates = rangeDates(from, to);
  const first = new Date(`${from}T00:00:00Z`);
  const lead = (first.getUTCDay() + 6) % 7;
  const cells: (string | null)[] = [...Array<null>(lead).fill(null), ...dates];
  while (cells.length % 7 !== 0) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** What a cell reads as: the shift, "Off", or empty. */
export function cellLabel(day: RosterDay): string {
  if (day.shift_name) return day.shift_name;
  return day.day_off ? "Off" : "";
}

/** The people on each shift on one date, for the calendar view. */
export function peopleByShift(rows: RosterRow[], date: string): { shift: string; people: string[] }[] {
  const map = new Map<string, string[]>();
  for (const row of rows) {
    const day = row.days.find((d) => d.date === date);
    if (!day?.shift_name) continue;
    map.set(day.shift_name, [...(map.get(day.shift_name) ?? []), row.employee_name]);
  }
  return [...map.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([shift, people]) => ({ shift, people }));
}
