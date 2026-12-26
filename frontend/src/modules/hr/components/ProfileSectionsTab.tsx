import { useEffect, useState } from "react";
import { parseApiError } from "../../../shared/api/errors";
import { DateInput } from "../../../shared/components/DateInput";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import {
  createSectionEntry,
  deleteSectionEntry,
  listSectionEntries,
  setSectionVerified,
  updateSectionEntry,
  type ProfileSectionEntry,
  type ProfileSectionKey,
} from "../api";

type FieldKind = "text" | "date" | "number" | "email" | "select" | "textarea";

interface FieldDef {
  key: string;
  label: string;
  kind?: FieldKind;
  required?: boolean;
  options?: { value: string; label: string }[];
}

interface SectionDef {
  key: ProfileSectionKey;
  title: string;
  empty: string;
  fields: FieldDef[];
  /** The line shown for one saved entry. */
  summary: (e: ProfileSectionEntry) => string;
  verifiable?: boolean;
}

const LEVELS = [
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
  { value: "expert", label: "Expert" },
];

const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const span = (e: ProfileSectionEntry) =>
  `${str(e.start_date)} – ${e.end_date ? str(e.end_date) : "present"}`;

export const PROFILE_SECTIONS: SectionDef[] = [
  {
    key: "addresses",
    title: "Addresses",
    empty: "No address added yet.",
    fields: [
      {
        key: "kind",
        label: "Type",
        kind: "select",
        required: true,
        options: [
          { value: "current", label: "Current" },
          { value: "permanent", label: "Permanent" },
        ],
      },
      { key: "line1", label: "Address line 1", required: true },
      { key: "line2", label: "Address line 2" },
      { key: "city", label: "City", required: true },
      { key: "state", label: "State" },
      { key: "postal_code", label: "Postal code" },
      { key: "country", label: "Country", required: true },
    ],
    summary: (e) =>
      `${e.kind === "permanent" ? "Permanent" : "Current"}: ${[e.line1, e.line2, e.city, e.state, e.postal_code, e.country]
        .filter(Boolean)
        .join(", ")}`,
  },
  {
    key: "emergency-contacts",
    title: "Emergency contacts",
    empty: "No emergency contact added yet.",
    fields: [
      { key: "name", label: "Name", required: true },
      { key: "relationship", label: "Relationship", required: true },
      { key: "phone", label: "Phone", required: true },
      { key: "alt_phone", label: "Other phone" },
      { key: "email", label: "Email", kind: "email" },
    ],
    summary: (e) => `${str(e.name)} (${str(e.relationship)}) · ${str(e.phone)}`,
  },
  {
    key: "skills",
    title: "Skills",
    empty: "No skills added yet.",
    fields: [
      { key: "name", label: "Skill", required: true },
      { key: "level", label: "Level", kind: "select", required: true, options: LEVELS },
      { key: "years_experience", label: "Years of experience", kind: "number" },
    ],
    summary: (e) =>
      `${str(e.name)} · ${LEVELS.find((l) => l.value === e.level)?.label ?? str(e.level)}` +
      (e.years_experience !== null && e.years_experience !== undefined ? ` · ${e.years_experience} yrs` : ""),
  },
  {
    key: "education",
    title: "Education",
    empty: "No education added yet.",
    verifiable: true,
    fields: [
      { key: "institution", label: "Institution", required: true },
      { key: "degree", label: "Degree", required: true },
      { key: "field_of_study", label: "Field of study" },
      { key: "start_date", label: "Start date", kind: "date", required: true },
      { key: "end_date", label: "End date", kind: "date" },
      { key: "grade", label: "Grade" },
    ],
    summary: (e) => `${str(e.degree)}, ${str(e.institution)} · ${span(e)}`,
  },
  {
    key: "experience",
    title: "Experience",
    empty: "No previous experience added yet.",
    verifiable: true,
    fields: [
      { key: "employer", label: "Employer", required: true },
      { key: "job_title", label: "Job title", required: true },
      { key: "start_date", label: "Start date", kind: "date", required: true },
      { key: "end_date", label: "End date", kind: "date" },
      { key: "description", label: "Description", kind: "textarea" },
    ],
    summary: (e) => `${str(e.job_title)}, ${str(e.employer)} · ${span(e)}`,
  },
];

function toBody(def: SectionDef, form: Record<string, string>): Record<string, string | number | null> {
  const body: Record<string, string | number | null> = {};
  for (const f of def.fields) {
    const raw = (form[f.key] ?? "").trim();
    if (raw === "") body[f.key] = null;
    else body[f.key] = f.kind === "number" ? Number(raw) : raw;
  }
  return body;
}

function SectionCard({
  employeeId,
  def,
  canEdit,
  canVerify,
}: {
  employeeId: string;
  def: SectionDef;
  canEdit: boolean;
  canVerify: boolean;
}) {
  const [rows, setRows] = useState<ProfileSectionEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState<ProfileSectionEntry | null>(null);

  useEffect(() => {
    listSectionEntries(employeeId, def.key)
      .then(setRows)
      .catch((err) => setError(parseApiError(err).message));
  }, [employeeId, def.key]);

  function open(entry: ProfileSectionEntry | null) {
    setError(null);
    setEditing(entry ? entry.id : "new");
    const next: Record<string, string> = {};
    for (const f of def.fields) next[f.key] = entry ? str(entry[f.key]) : f.options?.[0]?.value ?? "";
    setForm(next);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body = toBody(def, form);
      if (editing === "new") {
        const row = await createSectionEntry(employeeId, def.key, body);
        setRows((cur) => [...(cur ?? []), row]);
      } else if (editing) {
        const row = await updateSectionEntry(employeeId, def.key, editing, body);
        setRows((cur) => (cur ?? []).map((r) => (r.id === row.id ? row : r)));
      }
      setEditing(null);
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    try {
      await deleteSectionEntry(employeeId, def.key, deleting.id);
      setRows((cur) => (cur ?? []).filter((r) => r.id !== deleting.id));
      setDeleting(null);
    } catch (err) {
      setError(parseApiError(err).message);
      setDeleting(null);
    } finally {
      setBusy(false);
    }
  }

  async function verify(entry: ProfileSectionEntry, verified: boolean) {
    setError(null);
    try {
      const row = await setSectionVerified(employeeId, def.key as "education" | "experience", entry.id, verified);
      setRows((cur) => (cur ?? []).map((r) => (r.id === row.id ? row : r)));
    } catch (err) {
      setError(parseApiError(err).message);
    }
  }

  return (
    <section className="card stack" aria-label={def.title}>
      <div className="row-between">
        <h3>{def.title}</h3>
        {canEdit && editing === null && (
          <button type="button" className="btn btn-sm btn-outline" onClick={() => open(null)}>
            Add
          </button>
        )}
      </div>
      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}
      {rows === null && !error && <p className="text-muted">Loading…</p>}
      {rows && rows.length === 0 && editing === null && (
        <p className="text-muted">
          {def.empty}
          {canEdit ? " Use Add to record one." : ""}
        </p>
      )}
      {rows && rows.length > 0 && (
        <ul className="stack" aria-label={`${def.title} entries`}>
          {rows.map((r) => (
            <li key={r.id} className="row-between">
              <span>
                {def.summary(r)}
                {def.verifiable && (
                  <span className={r.verification_status === "verified" ? "badge badge-success" : "badge badge-muted"}>
                    {r.verification_status === "verified" ? "Verified" : "Not verified"}
                  </span>
                )}
              </span>
              <span className="row">
                {def.verifiable && canVerify && (
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost"
                    onClick={() => void verify(r, r.verification_status !== "verified")}
                  >
                    {r.verification_status === "verified" ? "Unverify" : "Verify"}
                  </button>
                )}
                {canEdit && (
                  <>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => open(r)}>
                      Edit
                    </button>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => setDeleting(r)}>
                      Delete
                    </button>
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {editing !== null && (
        <form className="stack" onSubmit={(e) => void save(e)} aria-label={`${def.title} form`}>
          {def.fields.map((f) => {
            const id = `${def.key}-${f.key}`;
            const label = `${f.label}${f.required ? "" : " (optional)"}`;
            const set = (v: string) => setForm({ ...form, [f.key]: v });
            return (
              <div className="field" key={f.key}>
                <label htmlFor={id}>{label}</label>
                {f.kind === "select" ? (
                  <select id={id} value={form[f.key] ?? ""} onChange={(e) => set(e.target.value)}>
                    {f.options?.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                ) : f.kind === "textarea" ? (
                  <textarea id={id} value={form[f.key] ?? ""} onChange={(e) => set(e.target.value)} />
                ) : f.kind === "date" ? (
                  <DateInput id={id} required={f.required} value={form[f.key] ?? ""} onChange={(e) => set(e.target.value)} />
                ) : (
                  <input
                    id={id}
                    type={f.kind === "number" ? "number" : f.kind === "email" ? "email" : "text"}
                    required={f.required}
                    value={form[f.key] ?? ""}
                    onChange={(e) => set(e.target.value)}
                  />
                )}
              </div>
            );
          })}
          <div className="row-end">
            <button type="button" className="btn btn-ghost" data-esc-back onClick={() => setEditing(null)} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      )}
      <ConfirmDialog
        open={deleting !== null}
        title={`Delete this entry?`}
        message={deleting ? def.summary(deleting) : ""}
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onCancel={() => setDeleting(null)}
      />
    </section>
  );
}

/**
 * Skills, education, experience, addresses and emergency contacts (package 25 phase 3,
 * finding 23). The server decides reach: the person and HR see all five; a manager sees
 * only a direct report's skills, read-only. HR verifies education and experience.
 */
export function ProfileSectionsTab({
  employeeId,
  sections,
  canEdit,
  canVerify,
}: {
  employeeId: string;
  sections: ProfileSectionKey[];
  canEdit: boolean;
  canVerify: boolean;
}) {
  return (
    <div className="stack">
      {PROFILE_SECTIONS.filter((d) => sections.includes(d.key)).map((def) => (
        <SectionCard key={def.key} employeeId={employeeId} def={def} canEdit={canEdit} canVerify={canVerify} />
      ))}
    </div>
  );
}
