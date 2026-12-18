import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { listLocations, type CompanyLocation } from "../../identity/api";
import {
  createWorkCalendar,
  deleteWorkCalendar,
  listWorkCalendars,
  updateWorkCalendar,
  type WorkCalendar,
  type WorkCalendarInput,
} from "../../time_leave/api";

/**
 * Work calendars (phase 7, package 7.2): each location's weekly offs, which Saturdays
 * are off, and half days. A shift with its own weekly offs overrides its location; a
 * location without a calendar follows the company work week.
 */

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const EMPTY: WorkCalendarInput = {
  name: "",
  location_id: "",
  weekend_days: [6, 7],
  saturday_off_weeks: [],
  half_day_weekdays: [],
};

function toggle(list: number[], value: number): number[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value].sort((a, b) => a - b);
}

export function WorkCalendarsTab() {
  // Create, edit and delete all need configure on time_leave.work_calendars (company).
  const canConfigure = useCan("time_leave.work_calendars", "configure", "company");
  const [calendars, setCalendars] = useState<WorkCalendar[] | null>(null);
  const [locations, setLocations] = useState<CompanyLocation[]>([]);
  const [form, setForm] = useState<WorkCalendarInput>(EMPTY);
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reload() {
    setCalendars(await listWorkCalendars());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    listLocations().then(setLocations).catch(() => setLocations([]));
  }, []);

  const locationName = (id: string) => locations.find((l) => l.id === id)?.name ?? "A location";
  const days = (list: number[]) => (list.length ? list.map((d) => WEEKDAYS[d - 1]).join(", ") : "None");

  async function save() {
    setError(null);
    try {
      const body = { ...form, name: form.name.trim() };
      if (editing) await updateWorkCalendar(editing, body);
      else await createWorkCalendar(body);
      setForm(EMPTY);
      setEditing(null);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  async function remove(id: string) {
    setError(null);
    try {
      await deleteWorkCalendar(id);
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  function dayBoxes(label: string, key: "weekend_days" | "half_day_weekdays") {
    return (
      <fieldset className="mb-3" aria-label={label}>
        <legend className="text-sm text-slate-800 mb-1">{label}</legend>
        <div className="flex gap-3 text-sm">
          {WEEKDAYS.map((name, i) => (
            <label key={name} className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={form[key].includes(i + 1)}
                onChange={() => setForm((f) => ({ ...f, [key]: toggle(f[key], i + 1) }))}
              />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
    );
  }

  return (
    <div>
      {error && (
        <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
          {error}
        </p>
      )}
      <section aria-labelledby="wc-list" className="mb-8">
        <h2 id="wc-list" className="text-base font-semibold text-slate-900">Work calendars</h2>
        <p className="text-sm text-slate-500 mb-2">
          A location without a calendar follows the company work week. A shift's own weekly offs win over both.
        </p>
        {calendars === null ? (
          <p className="text-slate-400">Loading…</p>
        ) : calendars.length === 0 ? (
          <p className="text-sm text-slate-600">No location calendars.{canConfigure ? " Add one below." : ""}</p>
        ) : (
          <table className="w-full text-left text-sm border-t border-slate-200">
            <thead className="text-slate-500">
              <tr>
                <th className="py-2 pr-4 font-medium">Location</th>
                <th className="py-2 pr-4 font-medium">Weekly off</th>
                <th className="py-2 pr-4 font-medium">Saturdays off</th>
                <th className="py-2 pr-4 font-medium">Half days</th>
                {canConfigure && <th className="py-2" />}
              </tr>
            </thead>
            <tbody>
              {calendars.map((c) => (
                <tr key={c.id} className="border-t border-slate-200">
                  <td className="py-2 pr-4">{locationName(c.location_id)}</td>
                  <td className="py-2 pr-4">{days(c.weekend_days)}</td>
                  <td className="py-2 pr-4">{c.saturday_off_weeks.length ? c.saturday_off_weeks.join(", ") : "None"}</td>
                  <td className="py-2 pr-4">{days(c.half_day_weekdays)}</td>
                  {canConfigure && (
                  <td className="py-2 text-right whitespace-nowrap">
                    <button
                      type="button"
                      aria-label={`Edit ${c.name}`}
                      className="text-indigo-700 hover:underline mr-3"
                      onClick={() => {
                        const { id, ...rest } = c;
                        setEditing(id);
                        setForm(rest);
                      }}
                    >
                      Edit
                    </button>
                    <button type="button" aria-label={`Delete ${c.name}`} className="text-slate-600 hover:underline" onClick={() => remove(c.id)}>
                      Delete
                    </button>
                  </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {canConfigure && (
      <section aria-labelledby="wc-form">
        <h2 id="wc-form" className="text-base font-semibold text-slate-900 mb-2">{editing ? "Edit calendar" : "New calendar"}</h2>
        <div className="grid grid-cols-2 gap-3 max-w-xl text-sm mb-3">
          <label>
            Name
            <input className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
          </label>
          <label>
            Location
            <select className="block w-full border border-slate-300 rounded-md px-2 py-1" value={form.location_id} onChange={(e) => setForm((f) => ({ ...f, location_id: e.target.value }))}>
              <option value="">Choose a location</option>
              {locations.map((l) => (<option key={l.id} value={l.id}>{l.name}</option>))}
            </select>
          </label>
        </div>
        {dayBoxes("Weekly off", "weekend_days")}
        <fieldset className="mb-3" aria-label="Saturdays of the month off">
          <legend className="text-sm text-slate-800 mb-1">Saturdays of the month also off</legend>
          <div className="flex gap-3 text-sm">
            {[1, 2, 3, 4, 5].map((w) => (
              <label key={w} className="flex items-center gap-1">
                <input
                  type="checkbox"
                  checked={form.saturday_off_weeks.includes(w)}
                  onChange={() => setForm((f) => ({ ...f, saturday_off_weeks: toggle(f.saturday_off_weeks, w) }))}
                />
                {["1st", "2nd", "3rd", "4th", "5th"][w - 1]}
              </label>
            ))}
          </div>
        </fieldset>
        {dayBoxes("Half days", "half_day_weekdays")}
        <div className="flex gap-2">
          <button type="button" disabled={!form.name.trim() || !form.location_id} onClick={save} className="px-4 py-2 bg-indigo-600 text-white text-sm rounded-md disabled:opacity-50">
            Save calendar
          </button>
          {editing && (
            <button type="button" onClick={() => { setEditing(null); setForm(EMPTY); }} className="px-4 py-2 border border-slate-300 text-sm rounded-md">
              Cancel
            </button>
          )}
        </div>
      </section>
      )}
    </div>
  );
}
