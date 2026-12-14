import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { canGrant } from "../../../app/useCan";
import { formatDate } from "../../../shared/utils/date";
import { getMyCompany, listLocations } from "../../identity/api";
import { listDepartments } from "../../hr/api";
import {
  cancelOptionalHoliday,
  copyHolidayYear,
  createHoliday,
  deleteHoliday,
  getHolidayRegions,
  getMyOptionalHolidays,
  importRegionalHolidays,
  listHolidays,
  listOptionalHolidayClaims,
  previewRegionalHolidays,
  takeOptionalHoliday,
  updateHoliday,
  type Holiday,
  type HolidayCreateInput,
} from "../api";

/**
 * Holidays (4.7, WP38). Everyone sees the year's list and their own optional holidays,
 * which they can take or cancel before the day. HR adds, edits and removes holidays,
 * limits one to a location or department, copies a year, imports a public list and sees
 * who took which optional holiday. The server decides who each holiday applies to.
 */

const EMPTY: HolidayCreateInput = {
  name: "",
  date: "",
  is_optional: false,
  description: "",
  applies_to_location_id: null,
  applies_to_department_id: null,
};

function weekday(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });
}

export function HolidaysPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const queryClient = useQueryClient();
  const isHr = canGrant(user, "time_leave.holidays", "configure", "company");

  const [year, setYear] = useState(() => new Date().getFullYear());
  const [appliesFilter, setAppliesFilter] = useState("all");
  const [tab, setTab] = useState<"list" | "taken">("list");
  const [editing, setEditing] = useState<Holiday | "new" | null>(null);
  const [importOpen, setImportOpen] = useState(false);

  const holidaysQuery = useQuery({ queryKey: ["holidays", year], queryFn: () => listHolidays(year) });
  const optionalQuery = useQuery({
    queryKey: ["optional-holidays", year],
    queryFn: () => getMyOptionalHolidays(year),
    retry: false,
  });
  const locationsQuery = useQuery({ queryKey: ["company-locations"], queryFn: listLocations, enabled: isHr });
  const departmentsQuery = useQuery({
    queryKey: ["departments", "holiday-pick"],
    queryFn: () => listDepartments({ limit: 100 }),
    enabled: isHr,
  });
  const claimsQuery = useQuery({
    queryKey: ["optional-holiday-claims", year],
    queryFn: () => listOptionalHolidayClaims(year),
    enabled: isHr && tab === "taken",
  });

  const locationName = useMemo(
    () => Object.fromEntries((locationsQuery.data ?? []).map((l) => [l.id, l.name])) as Record<string, string>,
    [locationsQuery.data],
  );
  const departmentName = useMemo(
    () =>
      Object.fromEntries((departmentsQuery.data?.items ?? []).map((d) => [d.id, d.name])) as Record<string, string>,
    [departmentsQuery.data],
  );
  const claimOf = useMemo(() => {
    const map: Record<string, string | null> = {};
    for (const item of optionalQuery.data?.holidays ?? []) map[item.holiday.id] = item.taken ? item.claim_id : null;
    return map;
  }, [optionalQuery.data]);

  const holidays = useMemo(() => {
    const rows = [...(holidaysQuery.data ?? [])].sort((a, b) => a.date.localeCompare(b.date));
    if (appliesFilter === "all") return rows;
    if (appliesFilter === "everyone")
      return rows.filter((h) => !h.applies_to_location_id && !h.applies_to_department_id);
    const [kind, id] = appliesFilter.split(":");
    return rows.filter((h) =>
      kind === "loc" ? h.applies_to_location_id === id : h.applies_to_department_id === id,
    );
  }, [holidaysQuery.data, appliesFilter]);

  const today = new Date().toISOString().slice(0, 10);

  async function refresh() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["holidays"] }),
      queryClient.invalidateQueries({ queryKey: ["optional-holidays"] }),
      queryClient.invalidateQueries({ queryKey: ["optional-holiday-claims"] }),
      queryClient.invalidateQueries({ queryKey: ["attendance-calendar"] }),
    ]);
  }

  async function run(work: () => Promise<unknown>, done: string) {
    try {
      await work();
      notify(done, "success");
      await refresh();
      return true;
    } catch (err) {
      notify(parseApiError(err).message, "error");
      return false;
    }
  }

  function appliesTo(h: Holiday): string {
    const parts = [
      h.applies_to_location_id ? locationName[h.applies_to_location_id] ?? "One location" : null,
      h.applies_to_department_id ? departmentName[h.applies_to_department_id] ?? "One department" : null,
    ].filter(Boolean);
    return parts.length ? parts.join(" · ") : "Everyone";
  }

  const optional = optionalQuery.data;

  return (
    <div className="flex h-full flex-col bg-slate-50">
      <PageHeader
        title={`Holidays ${year}`}
        breadcrumb="Leave & Attendance / Holidays"
        action={
          isHr && (
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn btn-sm" onClick={() => setImportOpen(true)}>
                Import public holidays
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() =>
                  run(async () => {
                    const r = await copyHolidayYear(year, year + 1);
                    notify(`${r.copied} copied to ${year + 1}, ${r.skipped} skipped.`, "info");
                  }, `Copied to ${year + 1}. Check festivals whose date moves each year.`)
                }
              >
                Copy to {year + 1}
              </button>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setEditing("new")}>
                + Add holiday
              </button>
            </div>
          )
        }
      />

      <div className="flex-1 space-y-4 overflow-y-auto p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3">
          <div className="flex items-center gap-2 text-sm">
            <button type="button" className="btn btn-sm" aria-label="Previous year" onClick={() => setYear(year - 1)}>
              ‹
            </button>
            <strong>{year}</strong>
            <button type="button" className="btn btn-sm" aria-label="Next year" onClick={() => setYear(year + 1)}>
              ›
            </button>
            <span className="ml-3 text-slate-500">{holidays.length} holidays</span>
          </div>
          {isHr && (
            <div className="flex items-center gap-3 text-sm">
              <label htmlFor="applies-filter" className="text-slate-500">
                Applies to
              </label>
              <select id="applies-filter" value={appliesFilter} onChange={(e) => setAppliesFilter(e.target.value)}>
                <option value="all">All holidays</option>
                <option value="everyone">Everyone</option>
                {(locationsQuery.data ?? []).map((l) => (
                  <option key={l.id} value={`loc:${l.id}`}>
                    Location: {l.name}
                  </option>
                ))}
                {(departmentsQuery.data?.items ?? []).map((d) => (
                  <option key={d.id} value={`dept:${d.id}`}>
                    Department: {d.name}
                  </option>
                ))}
              </select>
              <div className="inline-flex rounded-md border border-slate-200 p-0.5" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "list"}
                  className={`rounded px-3 py-1 ${tab === "list" ? "bg-indigo-50 text-indigo-700" : ""}`}
                  onClick={() => setTab("list")}
                >
                  Holidays
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === "taken"}
                  className={`rounded px-3 py-1 ${tab === "taken" ? "bg-indigo-50 text-indigo-700" : ""}`}
                  onClick={() => setTab("taken")}
                >
                  Optional holidays taken
                </button>
              </div>
            </div>
          )}
        </div>

        {optional && optional.holidays.length > 0 && (
          <div className="rounded-lg border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
            <strong>Your optional holidays:</strong> {optional.used} of {optional.allowed} taken in {optional.year}.{" "}
            Pick from the holidays marked Optional below. A taken one is a day off for you only, and you can
            cancel it until the day.
          </div>
        )}

        {tab === "taken" && isHr ? (
          <div className="rounded-lg border border-slate-200 bg-white">
            <table className="min-w-full text-sm">
              <thead className="text-left text-slate-500">
                <tr>
                  <th className="px-4 py-2">Date</th>
                  <th className="px-4 py-2">Holiday</th>
                  <th className="px-4 py-2">Employee</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody>
                {(claimsQuery.data ?? []).map((c) => (
                  <tr key={c.id} className="border-t border-slate-100">
                    <td className="px-4 py-2">{formatDate(c.holiday_date)}</td>
                    <td className="px-4 py-2">{c.holiday_name}</td>
                    <td className="px-4 py-2">{c.employee_name}</td>
                    <td className="px-4 py-2 text-right">
                      {c.holiday_date >= today && (
                        <button
                          type="button"
                          className="text-slate-500 hover:underline"
                          onClick={() => run(() => cancelOptionalHoliday(c.id), "Cancelled.")}
                        >
                          Cancel
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {claimsQuery.data?.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-4 py-6 text-center text-slate-400">
                      Nobody has taken an optional holiday in {year}.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="rounded-lg border border-slate-200 bg-white">
            {holidaysQuery.isLoading ? (
              <p className="p-6 text-slate-400">Loading…</p>
            ) : holidays.length === 0 ? (
              <p className="p-6 text-center text-slate-400">No holidays in {year} yet.</p>
            ) : (
              <table className="min-w-full text-sm">
                <thead className="text-left text-slate-500">
                  <tr>
                    <th className="px-4 py-2">Date</th>
                    <th className="px-4 py-2">Holiday</th>
                    <th className="px-4 py-2">Type</th>
                    {isHr && <th className="px-4 py-2">Applies to</th>}
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {holidays.map((h) => {
                    const past = h.date < today;
                    const claimId = claimOf[h.id];
                    const canTake = h.id in claimOf;
                    return (
                      <tr key={h.id} className={`border-t border-slate-100 ${past ? "text-slate-400" : ""}`}>
                        <td className="whitespace-nowrap px-4 py-2">
                          {formatDate(h.date)} <span className="text-slate-400">{weekday(h.date)}</span>
                        </td>
                        <td className="px-4 py-2">
                          <div className="font-medium">{h.name}</div>
                          {h.description && <div className="text-xs text-slate-500">{h.description}</div>}
                        </td>
                        <td className="px-4 py-2">
                          {h.is_optional ? (
                            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs text-amber-800">Optional</span>
                          ) : (
                            <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-xs text-emerald-800">
                              Day off
                            </span>
                          )}
                          {claimId && <span className="ml-2 text-xs text-indigo-700">Taken by you</span>}
                        </td>
                        {isHr && <td className="px-4 py-2 text-slate-600">{appliesTo(h)}</td>}
                        <td className="whitespace-nowrap px-4 py-2 text-right">
                          {canTake && !past && !claimId && (
                            <button
                              type="button"
                              className="mr-3 text-indigo-600 hover:underline"
                              onClick={() => run(() => takeOptionalHoliday(h.id), `${h.name} taken.`)}
                            >
                              Take
                            </button>
                          )}
                          {claimId && !past && (
                            <button
                              type="button"
                              className="mr-3 text-slate-500 hover:underline"
                              onClick={() => run(() => cancelOptionalHoliday(claimId), "Cancelled.")}
                            >
                              Cancel
                            </button>
                          )}
                          {isHr && (
                            <>
                              <button
                                type="button"
                                className="mr-3 text-indigo-600 hover:underline"
                                onClick={() => setEditing(h)}
                              >
                                Edit
                              </button>
                              {!past && (
                                <button
                                  type="button"
                                  aria-label={`Remove ${h.name}`}
                                  className="text-red-600 hover:underline"
                                  onClick={() => {
                                    if (confirm(`Remove ${h.name}?`))
                                      void run(() => deleteHoliday(h.id), "Holiday removed.");
                                  }}
                                >
                                  Remove
                                </button>
                              )}
                            </>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>

      {editing && (
        <HolidayForm
          initial={editing === "new" ? EMPTY : editing}
          locations={(locationsQuery.data ?? []).map((l) => ({ id: l.id, label: l.name }))}
          departments={(departmentsQuery.data?.items ?? []).map((d) => ({ id: d.id, label: d.name }))}
          onClose={() => setEditing(null)}
          onSave={async (input) => {
            const ok = await run(
              () => (editing === "new" ? createHoliday(input) : updateHoliday(editing.id, input)),
              editing === "new" ? "Holiday added." : "Holiday saved.",
            );
            if (ok) setEditing(null);
          }}
        />
      )}

      {importOpen && (
        <ImportDialog
          year={year}
          onClose={() => setImportOpen(false)}
          onImport={async (params) => {
            const ok = await run(() => importRegionalHolidays(params), "Holidays imported.");
            if (ok) {
              setImportOpen(false);
              setYear(params.year);
            }
          }}
        />
      )}
    </div>
  );
}

interface Option {
  id: string;
  label: string;
}

function HolidayForm({
  initial,
  locations,
  departments,
  onClose,
  onSave,
}: {
  initial: HolidayCreateInput;
  locations: Option[];
  departments: Option[];
  onClose: () => void;
  onSave: (input: HolidayCreateInput) => Promise<void>;
}) {
  const [form, setForm] = useState<HolidayCreateInput>({
    name: initial.name,
    date: initial.date,
    is_optional: initial.is_optional ?? false,
    description: initial.description ?? "",
    applies_to_location_id: initial.applies_to_location_id ?? null,
    applies_to_department_id: initial.applies_to_department_id ?? null,
  });
  const [saving, setSaving] = useState(false);
  const isNew = !initial.name;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true">
      <form
        className="w-full max-w-lg space-y-3 rounded-lg bg-white p-6 shadow-xl"
        onSubmit={async (e) => {
          e.preventDefault();
          setSaving(true);
          await onSave({ ...form, name: form.name.trim(), description: form.description?.trim() || null });
          setSaving(false);
        }}
      >
        <h3 className="text-lg font-semibold">{isNew ? "Add holiday" : "Edit holiday"}</h3>
        <div className="field">
          <label htmlFor="holiday-name">Name</label>
          <input
            id="holiday-name"
            required
            maxLength={150}
            value={form.name}
            placeholder="For example: Company foundation day"
            onChange={(e) => setForm({ ...form, name: e.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor="holiday-date">Date</label>
          <input
            id="holiday-date"
            type="date"
            required
            value={form.date}
            onChange={(e) => setForm({ ...form, date: e.target.value })}
          />
        </div>
        <div className="field">
          <label htmlFor="holiday-description">Description (optional)</label>
          <input
            id="holiday-description"
            maxLength={500}
            value={form.description ?? ""}
            onChange={(e) => setForm({ ...form, description: e.target.value })}
          />
        </div>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={form.is_optional ?? false}
            onChange={(e) => setForm({ ...form, is_optional: e.target.checked })}
          />
          <span>
            Optional holiday
            <span className="block text-xs text-slate-500">
              Not a day off for everyone. Each person may take a few a year (Settings → Leave → Optional holidays).
            </span>
          </span>
        </label>
        <div className="grid grid-cols-2 gap-3">
          <div className="field">
            <label htmlFor="holiday-location">Location</label>
            <select
              id="holiday-location"
              value={form.applies_to_location_id ?? ""}
              onChange={(e) => setForm({ ...form, applies_to_location_id: e.target.value || null })}
            >
              <option value="">All locations</option>
              {locations.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="holiday-department">Department</label>
            <select
              id="holiday-department"
              value={form.applies_to_department_id ?? ""}
              onChange={(e) => setForm({ ...form, applies_to_department_id: e.target.value || null })}
            >
              <option value="">All departments</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {isNew ? "Add holiday" : "Save holiday"}
          </button>
        </div>
      </form>
    </div>
  );
}

function ImportDialog({
  year,
  onClose,
  onImport,
}: {
  year: number;
  onClose: () => void;
  onImport: (params: { country: string; state: string; year: number }) => Promise<void>;
}) {
  const companyQuery = useQuery({ queryKey: ["my-company"], queryFn: getMyCompany });
  const regionsQuery = useQuery({ queryKey: ["holiday-regions"], queryFn: getHolidayRegions });
  const [country, setCountry] = useState("");
  const [state, setState] = useState("");
  const [importYear, setImportYear] = useState(year);

  // Start from the company's own country and state; nothing is assumed.
  useEffect(() => {
    if (!country && companyQuery.data?.country) {
      setCountry(companyQuery.data.country.toUpperCase());
      setState(companyQuery.data.state ?? "");
    }
  }, [companyQuery.data, country]);

  const regions = regionsQuery.data ?? {};
  const states = regions[country]?.states ?? [];
  useEffect(() => {
    if (states.length && !states.includes(state)) setState(states[0]);
  }, [states, state]);

  const previewQuery = useQuery({
    queryKey: ["regional-preview", country, state, importYear],
    queryFn: () => previewRegionalHolidays({ country, state, year: importYear }),
    enabled: Boolean(country && state),
  });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="dialog" aria-modal="true">
      <div className="w-full max-w-xl space-y-3 rounded-lg bg-white p-6 shadow-xl">
        <h3 className="text-lg font-semibold">Import public holidays</h3>
        <p className="text-sm text-slate-500">
          A starting list for a region. These lists are not independently verified: check every date against
          the official notification before relying on it.
        </p>
        <div className="grid grid-cols-3 gap-3">
          <div className="field">
            <label htmlFor="import-country">Country</label>
            <select id="import-country" value={country} onChange={(e) => setCountry(e.target.value)}>
              <option value="">Choose…</option>
              {Object.entries(regions).map(([code, info]) => (
                <option key={code} value={code}>
                  {info.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="import-state">Region</label>
            <select id="import-state" value={state} onChange={(e) => setState(e.target.value)}>
              {states.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="import-year">Year</label>
            <input
              id="import-year"
              type="number"
              min={2000}
              max={2100}
              value={importYear}
              onChange={(e) => setImportYear(Number(e.target.value))}
            />
          </div>
        </div>
        <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded border border-slate-100 text-sm">
          {(previewQuery.data ?? []).map((h) => (
            <li key={`${h.date}-${h.name}`} className="flex justify-between px-3 py-1.5">
              <span>{h.name}</span>
              <span className="text-slate-500">
                {formatDate(h.date)}
                {h.is_optional ? " · Optional" : ""}
              </span>
            </li>
          ))}
          {previewQuery.data?.length === 0 && <li className="px-3 py-3 text-slate-400">No list for this region.</li>}
        </ul>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!country || !state || !previewQuery.data?.length}
            onClick={() => onImport({ country, state, year: importYear })}
          >
            Import {previewQuery.data?.length ?? 0} holidays
          </button>
        </div>
      </div>
    </div>
  );
}
