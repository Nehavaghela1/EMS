import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { CompanyDelegationsCard } from "../../platform/components/CompanyDelegationsCard";
import { useCanEdit } from "../../../app/useCanEdit";
import { listEmployees, listGroups, type GroupListItem } from "../../hr/api";
import {
  createApprovalFlow,
  deleteApprovalFlow,
  listApprovalForms,
  updateApprovalFlow,
  type ApprovalFlow,
  type ApprovalFlowInput,
  type ApprovalForm,
  type ApprovalLevel,
  type ApprovalLevelKind,
} from "../../platform/api";

/**
 * Approvals (phase 4, package 4.2; API Spec 10.2d).
 *
 * Every form that can go through approval. Each shows its shipped default and the
 * flows the company configured, in the order they are tried: the first flow whose
 * group holds the requester is used. A flow has levels (who approves, in order), a
 * reminder and an escalation limit, and whether HR can always decide.
 */

const KIND_LABELS: Record<ApprovalLevelKind, string> = {
  reporting_chain: "Any manager up the reporting chain",
  reporting_manager: "Direct reporting manager",
  department_head: "Head of the requester's department",
  role: "Anyone with a role",
  employee: "A named person",
};
/** Light tints so each form reads as its own card. */
const CARD_TINTS = [
  "settings-card--indigo",
  "settings-card--sky",
  "settings-card--emerald",
  "settings-card--amber",
  "settings-card--rose",
  "settings-card--violet",
];
const ROLE_LABELS: Record<string, string> = { hr_admin: "HR admin", owner: "Owner", manager: "Manager" };

type LevelDraft = { kind: ApprovalLevelKind; role: string | null; employee_id: string | null };
type Draft = Omit<ApprovalFlowInput, "levels"> & { id: string | null; levels: LevelDraft[] };

function describe(level: ApprovalLevel | LevelDraft, names: Record<string, string>): string {
  if (level.kind === "role") return `${KIND_LABELS.role}: ${ROLE_LABELS[level.role ?? ""] ?? level.role}`;
  if (level.kind === "employee") {
    const name = ("employee_name" in level && level.employee_name) || names[level.employee_id ?? ""];
    return `${KIND_LABELS.employee}: ${name ?? "unknown"}`;
  }
  return KIND_LABELS[level.kind];
}

function toDraft(form: string, flow?: ApprovalFlow): Draft {
  if (!flow) {
    return {
      id: null,
      form,
      name: "",
      group_id: null,
      position: 0,
      turnaround_days: null,
      escalate_after_days: null,
      hr_can_always_decide: true,
      levels: [{ kind: "reporting_manager", role: null, employee_id: null }],
    };
  }
  return {
    id: flow.id,
    form,
    name: flow.name,
    group_id: flow.group_id,
    position: flow.position,
    turnaround_days: flow.turnaround_days,
    escalate_after_days: flow.escalate_after_days,
    hr_can_always_decide: flow.hr_can_always_decide,
    levels: flow.levels.map((l) => ({ kind: l.kind, role: l.role, employee_id: l.employee_id })),
  };
}

function days(value: string): number | null {
  const n = Number(value);
  return value.trim() === "" || !Number.isFinite(n) ? null : n;
}

export function ApprovalsPage() {
  // Add, edit and delete a flow: POST/PUT/DELETE /approval-flows, platform.approvals configure company.
  const { canConfigure } = useCanEdit("platform.approvals", "company");
  // The editor's group picker: GET /groups (hr.groups view company). Names of named-person
  // approvers: GET /employees (hr.employees view team).
  const canListGroups = useCan("hr.groups", "view", "company");
  const canListPeople = useCan("hr.employees", "view", "team");
  const [forms,setForms] = useState<ApprovalForm[] | null>(null);
  const [groups, setGroups] = useState<GroupListItem[]>([]);
  const [people, setPeople] = useState<Record<string, string>>({});
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  async function reload() {
    setForms(await listApprovalForms());
  }

  useEffect(() => {
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    if (canConfigure && canListGroups) {
      listGroups()
        .then(setGroups)
        .catch(() => setGroups([]));
    }
    if (canListPeople) {
      listEmployees({ limit: 100 })
        .then((page) =>
          setPeople(
            Object.fromEntries(
              page.items.map((e) => [e.id, [e.first_name, e.last_name].filter(Boolean).join(" ")]),
            ),
          ),
        )
        .catch(() => setPeople({}));
    }
  }, [canConfigure, canListGroups, canListPeople]);

  function change(patch: Partial<Draft>) {
    setStatus(null);
    setDraft((d) => (d ? { ...d, ...patch } : d));
  }

  function setLevel(index: number, patch: Partial<LevelDraft>) {
    if (!draft) return;
    change({ levels: draft.levels.map((l, i) => (i === index ? { ...l, ...patch } : l)) });
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    setError(null);
    const body: ApprovalFlowInput = {
      form: draft.form,
      name: draft.name.trim(),
      group_id: draft.group_id,
      position: draft.position,
      turnaround_days: draft.turnaround_days,
      escalate_after_days: draft.escalate_after_days,
      hr_can_always_decide: draft.hr_can_always_decide,
      levels: draft.levels.map((l) => ({
        kind: l.kind,
        role: l.kind === "role" ? l.role : null,
        employee_id: l.kind === "employee" ? l.employee_id : null,
      })),
    };
    try {
      if (draft.id) await updateApprovalFlow(draft.id, body);
      else await createApprovalFlow(body);
      await reload();
      setDraft(null);
      setStatus("Approval flow saved.");
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!draft?.id) return;
    setBusy(true);
    try {
      await deleteApprovalFlow(draft.id);
      setConfirmDelete(false);
      setDraft(null);
      await reload();
      setStatus("Approval flow deleted.");
    } catch (err: unknown) {
      setConfirmDelete(false);
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  const formLabel = forms?.find((f) => f.key === draft?.form)?.label ?? "";

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title={draft ? `${formLabel}: ${draft.id ? draft.name : "new flow"}` : undefined}
          action={
            draft ? (
              <div className="flex gap-2">
                <button
                  type="button"
                  data-esc-back
                  onClick={() => setDraft(null)}
                  className="px-4 py-2 border border-slate-300 text-sm rounded-md"
                >
                  Back to approvals
                </button>
                <button
                  type="button"
                  onClick={save}
                  disabled={busy || !draft.name.trim() || draft.levels.length === 0}
                  className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
                >
                  {busy ? "Saving…" : "Save"}
                </button>
              </div>
            ) : undefined
          }
        />
      </div>
      <div className={`px-8 py-6 flex-1 overflow-auto ${draft ? "max-w-4xl" : ""}`}>
        {error && (
          <p role="alert" className="mb-4 text-sm text-red-700 border border-red-200 rounded-md px-4 py-3">
            {error}
          </p>
        )}
        {status && (
          <p role="status" className="mb-4 text-sm text-slate-700 border border-slate-200 rounded-md px-4 py-3">
            {status}
          </p>
        )}

        {!draft &&
          (forms === null
            ? !error && <p className="text-slate-400">Loading approvals…</p>
            : (
                <div className="grid gap-5 lg:grid-cols-2">
                  {forms.map((form, index) => (
                    <section
                      key={form.key}
                      aria-labelledby={`form-${form.key}`}
                      className={`settings-card ${CARD_TINTS[index % CARD_TINTS.length]} flex flex-col`}
                    >
                      <h2 id={`form-${form.key}`} className="text-base font-semibold text-slate-900">
                        {form.label}
                      </h2>
                      <p className="text-sm text-slate-600 mt-1 mb-4">{form.description}</p>
                      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                        <table className="w-full text-left text-sm">
                          <thead className="bg-slate-50 text-slate-500">
                            <tr>
                              <th className="font-medium">Flow</th>
                              <th className="font-medium">Applies to</th>
                              <th className="font-medium">Approvers, in order</th>
                            </tr>
                          </thead>
                          <tbody>
                            {form.flows.map((flow) => (
                              <tr key={flow.id} className="border-t border-slate-200">
                                <td>
                                  {canConfigure ? (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setStatus(null);
                                        setDraft(toDraft(form.key, flow));
                                      }}
                                      className="text-indigo-700 hover:underline"
                                    >
                                      {flow.name}
                                    </button>
                                  ) : (
                                    flow.name
                                  )}
                                </td>
                                <td>{flow.group_name ?? "Everyone"}</td>
                                <td>{flow.levels.map((l) => describe(l, people)).join(" → ")}</td>
                              </tr>
                            ))}
                            <tr className="border-t border-slate-200 text-slate-500">
                              <td>Default</td>
                              <td>Everyone else</td>
                              <td>
                                {form.default_levels.map((l) => describe(l, people)).join(" → ")}; HR can always decide
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                      {canConfigure && (
                        <div className="mt-auto pt-4">
                          <button
                            type="button"
                            onClick={() => {
                              setStatus(null);
                              setDraft(toDraft(form.key));
                            }}
                            className="px-3 py-1.5 text-sm font-medium rounded-lg bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50"
                          >
                            <span aria-hidden="true">+ </span>Add flow to {form.label}
                          </button>
                        </div>
                      )}
                    </section>
                  ))}
                </div>
              ))}

        {draft && (
          <>
            <section aria-labelledby="flow-details" className="mb-8">
              <h2 id="flow-details" className="text-base font-semibold text-slate-900">
                Details
              </h2>
              <p className="text-sm text-slate-500 mb-3">
                Flows are tried in order; the first one whose group holds the requester is used.
              </p>
              <label htmlFor="flow-name" className="block text-sm text-slate-800 mb-1">
                Name
              </label>
              <input
                id="flow-name"
                value={draft.name}
                onChange={(e) => change({ name: e.target.value })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-full mb-3"
              />
              <label htmlFor="flow-group" className="block text-sm text-slate-800 mb-1">
                Applies to
              </label>
              <select
                id="flow-group"
                value={draft.group_id ?? ""}
                onChange={(e) => change({ group_id: e.target.value || null })}
                className="border border-slate-300 rounded px-2 py-1 text-sm mb-3"
              >
                <option value="">Everyone</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </select>
              <label htmlFor="flow-position" className="block text-sm text-slate-800 mb-1">
                Order
              </label>
              <input
                id="flow-position"
                type="number"
                min={0}
                value={draft.position}
                onChange={(e) => change({ position: Number(e.target.value) || 0 })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-24"
              />
            </section>

            <section aria-labelledby="flow-levels" className="mb-8">
              <h2 id="flow-levels" className="text-base font-semibold text-slate-900">
                Approvers
              </h2>
              <p className="text-sm text-slate-500 mb-3">
                Each level approves in turn. A level with nobody to ask is skipped.
              </p>
              {draft.levels.map((level, i) => (
                <div key={i} className="flex gap-2 items-center py-2 border-b border-slate-200">
                  <span className="text-sm text-slate-500 w-14">Level {i + 1}</span>
                  <select
                    aria-label={`Level ${i + 1} approver`}
                    value={level.kind}
                    onChange={(e) =>
                      setLevel(i, { kind: e.target.value as ApprovalLevelKind, role: null, employee_id: null })
                    }
                    className="border border-slate-300 rounded px-2 py-1 text-sm"
                  >
                    {(Object.keys(KIND_LABELS) as ApprovalLevelKind[]).map((k) => (
                      <option key={k} value={k}>
                        {KIND_LABELS[k]}
                      </option>
                    ))}
                  </select>
                  {level.kind === "role" && (
                    <select
                      aria-label={`Level ${i + 1} role`}
                      value={level.role ?? ""}
                      onChange={(e) => setLevel(i, { role: e.target.value || null })}
                      className="border border-slate-300 rounded px-2 py-1 text-sm"
                    >
                      <option value="">Choose a role…</option>
                      {Object.entries(ROLE_LABELS).map(([value, label]) => (
                        <option key={value} value={value}>
                          {label}
                        </option>
                      ))}
                    </select>
                  )}
                  {level.kind === "employee" && (
                    <select
                      aria-label={`Level ${i + 1} person`}
                      value={level.employee_id ?? ""}
                      onChange={(e) => setLevel(i, { employee_id: e.target.value || null })}
                      className="border border-slate-300 rounded px-2 py-1 text-sm"
                    >
                      <option value="">Choose a person…</option>
                      {Object.entries(people).map(([id, name]) => (
                        <option key={id} value={id}>
                          {name}
                        </option>
                      ))}
                    </select>
                  )}
                  {draft.levels.length > 1 && (
                    <button
                      type="button"
                      aria-label={`Remove level ${i + 1}`}
                      onClick={() => change({ levels: draft.levels.filter((_, j) => j !== i) })}
                      className="text-sm text-slate-500 hover:text-red-700"
                    >
                      ✕
                    </button>
                  )}
                </div>
              ))}
              {draft.levels.length < 5 && (
                <button
                  type="button"
                  onClick={() =>
                    change({ levels: [...draft.levels, { kind: "role", role: "hr_admin", employee_id: null }] })
                  }
                  className="mt-2 text-sm text-indigo-700 hover:underline"
                >
                  Add level
                </button>
              )}
            </section>

            <section aria-labelledby="flow-turnaround" className="mb-8">
              <h2 id="flow-turnaround" className="text-base font-semibold text-slate-900">
                Turnaround
              </h2>
              <p className="text-sm text-slate-500 mb-3">
                Remind approvers when a request waits too long, then move it on. Leave empty for never.
              </p>
              <label htmlFor="flow-remind" className="block text-sm text-slate-800 mb-1">
                Remind after (days)
              </label>
              <input
                id="flow-remind"
                type="number"
                min={1}
                max={90}
                value={draft.turnaround_days ?? ""}
                onChange={(e) => change({ turnaround_days: days(e.target.value) })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-24 mb-3"
              />
              <label htmlFor="flow-escalate" className="block text-sm text-slate-800 mb-1">
                Move to the next approver after (days)
              </label>
              <input
                id="flow-escalate"
                type="number"
                min={1}
                max={90}
                value={draft.escalate_after_days ?? ""}
                onChange={(e) => change({ escalate_after_days: days(e.target.value) })}
                className="border border-slate-300 rounded px-2 py-1 text-sm w-24 mb-3"
              />
              <label className="flex items-center gap-2 text-sm text-slate-800">
                <input
                  type="checkbox"
                  checked={draft.hr_can_always_decide}
                  onChange={(e) => change({ hr_can_always_decide: e.target.checked })}
                />
                HR can always decide, at any level
              </label>
            </section>

            {draft.id && (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="text-sm text-red-700 hover:underline"
              >
                Delete flow
              </button>
            )}
          </>
        )}
        <CompanyDelegationsCard canEnd={canConfigure} />
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Delete flow"
        message="Delete this flow? Requests already waiting keep the approvers they started with."
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={remove}
        onCancel={() => setConfirmDelete(false)}
      />
    </div>
  );
}
