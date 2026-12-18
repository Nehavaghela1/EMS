import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../../../shared/components/PageHeader";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { PeopleCountLink } from "../../../shared/components/PeopleCountLink";
import { usePagination } from "../../../shared/hooks/usePagination";
import { SavedViews } from "../../../shared/components/SavedViews";
import { applyViewColumns, applyViewCriteria, cellText, viewColumnsOf, type AppliedView } from "../../../shared/components/savedViewRules";
import { parseApiError } from "../../../shared/api/errors";
import { useToast } from "../../../app/toast-context";
import { useAuth } from "../../../app/auth-context";
import { getCompanySettings } from "../../identity/api";
import {
  createDepartment,
  deleteDepartment,
  listDepartments,
  listEmployees,
  updateDepartment,
  type Department,
  type DepartmentUpdateInput,
} from "../api";
import { departmentFormSchema } from "../schemas";
import { canGrant } from "../../../app/useCan";

/**
 * Departments (2.1, 6.1, WP39). HR sees each department's head, deputy, headcount
 * against its limit, cost centre and status, and edits them. A department is
 * deactivated rather than deleted once it has history. The company-wide rules (code
 * required, tree depth, what happens at the headcount limit, whether heads see their
 * department) live in Settings → Department rules; who may manage departments is the
 * "Departments" row in Roles and permissions.
 */

const CLEARANCE_LABEL: Record<string, string> = { it: "IT", finance: "Finance", hr: "HR" };

export function DepartmentListPage() {
  const { user } = useAuth();
  const isAdmin = canGrant(user, "hr.departments", "configure", "company");
  const { page, limit, setPage } = usePagination();
  const [savedView, setSavedView] = useState<AppliedView | null>(null);
  const [sort, setSort] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const departmentsQuery = useQuery({
    queryKey: ["departments", { page, limit }],
    queryFn: () => listDepartments({ page, limit }),
    placeholderData: (prev) => prev,
  });
  const peopleQuery = useQuery({
    queryKey: ["employees", "department-heads"],
    queryFn: () => listEmployees({ is_active: true, limit: 100 }),
    enabled: isAdmin,
  });
  const rulesQuery = useQuery({
    queryKey: ["company-settings"],
    queryFn: getCompanySettings,
    enabled: isAdmin,
  });

  const [editing, setEditing] = useState<Department | "new" | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Department | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const personName = (id: string | null | undefined) => {
    if (!id) return "—";
    const p = peopleQuery.data?.items.find((e) => e.id === id);
    return p ? `${p.first_name} ${p.last_name ?? ""}`.trim() : "—";
  };

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ["departments"] });
  }

  async function handleDelete() {
    if (!deleteTarget) return;
    setBusy(true);
    setDeleteError(null);
    try {
      await deleteDepartment(deleteTarget.id);
      notify("Department deleted.");
      setDeleteTarget(null);
      await refresh();
    } catch (err) {
      setDeleteError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  async function setActive(d: Department, active: boolean) {
    try {
      await updateDepartment(d.id, { is_active: active });
      notify(active ? `${d.name} is active again.` : `${d.name} deactivated.`);
      await refresh();
    } catch (err) {
      notify(parseApiError(err).message, "error");
    }
  }

  const columns: DataTableColumn<Department>[] = [
    {
      key: "name",
      label: "Name",
      sortable: true,
      render: (d) => (
        <span>
          {d.name}
          {d.is_active === false && <span className="badge badge-muted ml-2">Inactive</span>}
        </span>
      ),
    },
    { key: "code", label: "Code", render: (d) => d.code ?? "—" },
    {
      key: "parent",
      label: "Part of",
      render: (d) => departmentsQuery.data?.items.find((x) => x.id === d.parent_id)?.name ?? "—",
    },
    ...(isAdmin
      ? [
          {
            key: "head",
            label: "Head / deputy",
            render: (d: Department) => (
              <span>
                {personName(d.head_employee_id)}
                {d.deputy_head_employee_id && (
                  <span className="block text-xs text-slate-500">Deputy: {personName(d.deputy_head_employee_id)}</span>
                )}
              </span>
            ),
          } satisfies DataTableColumn<Department>,
        ]
      : [{ key: "description", label: "Description", render: (d: Department) => d.description ?? "—" }]),
    {
      key: "employee_count",
      label: "Employees",
      render: (d) => (
        <PeopleCountLink count={d.employee_count} filter={{ department_id: d.id }}>
          <span
            className={"badge " + (d.over_limit ? "badge-danger" : d.employee_count > 0 ? "badge-primary" : "badge-muted")}
            style={{ fontWeight: 600 }}
            title={d.over_limit ? "Over its headcount limit" : undefined}
          >
            {d.headcount_limit ? `${d.employee_count} / ${d.headcount_limit}` : `${d.employee_count} staff`}
          </span>
        </PeopleCountLink>
      ),
    },
    ...(isAdmin
      ? [
          { key: "cost_centre", label: "Cost centre", render: (d: Department) => d.cost_centre ?? "—" },
          {
            key: "actions",
            label: "",
            render: (d: Department) => (
              <div className="row" style={{ alignItems: "center", gap: "6px" }}>
                <button className="btn btn-sm" onClick={() => setEditing(d)}>
                  Edit
                </button>
                {d.is_active === false ? (
                  <button className="btn btn-sm" onClick={() => setActive(d, true)}>
                    Activate
                  </button>
                ) : (
                  <button
                    className="btn btn-sm"
                    onClick={() => setActive(d, false)}
                    disabled={d.employee_count > 0}
                    title={d.employee_count > 0 ? "Move its employees out first" : "Keeps its history; takes nobody new"}
                  >
                    Deactivate
                  </button>
                )}
                {d.employee_count > 0 ? (
                  <button
                    className="btn btn-sm"
                    disabled
                    style={{
                      opacity: 0.5,
                      cursor: "not-allowed",
                      backgroundColor: "var(--color-bg, #f1f5f9)",
                      color: "var(--color-text-muted, #64748b)",
                      border: "1px solid var(--color-border, #cbd5e1)",
                    }}
                    title={`Reassign ${d.employee_count} employee${d.employee_count > 1 ? "s" : ""} before deleting`}
                  >
                    Locked ({d.employee_count})
                  </button>
                ) : (
                  <button className="btn btn-sm btn-danger" onClick={() => setDeleteTarget(d)}>
                    Delete
                  </button>
                )}
              </div>
            ),
          } satisfies DataTableColumn<Department>,
        ]
      : []),
  ];

  const rules = rulesQuery.data?.filter((s) => s.section === "departments") ?? [];
  const ruleText = (s: (typeof rules)[number]) =>
    typeof s.value === "boolean" ? (s.value ? "Yes" : "No") : String(s.value);

  return (
    <div>
      <PageHeader
        action={
          isAdmin ? (
            <button className="btn btn-primary" onClick={() => setEditing("new")}>
              + New department
            </button>
          ) : undefined
        }
      />

      {isAdmin && rules.length > 0 && (
        <div className="card mb-4 text-sm" aria-label="Department rules">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <ul className="space-y-0.5">
              {rules.map((s) => (
                <li key={s.key}>
                  {s.label}: <strong>{ruleText(s)}</strong>
                </li>
              ))}
            </ul>
            <div className="flex flex-col items-end gap-1">
              <Link to="/settings/department-rules" className="text-indigo-600 hover:underline">
                Change department rules
              </Link>
              <Link to="/settings/permissions?area=people" className="text-indigo-600 hover:underline">
                Who can manage departments
              </Link>
            </div>
          </div>
        </div>
      )}

      {editing && (
        <DepartmentForm
          initial={editing === "new" ? null : editing}
          people={(peopleQuery.data?.items ?? []).map((p) => ({
            id: p.id,
            label: `${p.first_name} ${p.last_name ?? ""}`.trim(),
          }))}
          onDone={async () => {
            setEditing(null);
            await refresh();
          }}
          onCancel={() => setEditing(null)}
        />
      )}

      <div className="mb-3">
        <SavedViews entity="departments" columns={viewColumnsOf(columns)} onChange={setSavedView} />
      </div>
      <DataTable
        columns={applyViewColumns(columns, savedView)}
        page={departmentsQuery.data ? { ...departmentsQuery.data, items: applyViewCriteria(departmentsQuery.data.items, savedView, cellText(columns)) } : undefined}
        isLoading={departmentsQuery.isLoading}
        isError={departmentsQuery.isError}
        error={departmentsQuery.error}
        currentPage={page}
        onPageChange={setPage}
        sort={sort}
        onSortChange={setSort}
        emptyMessage="No departments yet."
        rowKey={(d) => d.id}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete department?"
        message={
          deleteError ??
          `This cannot be undone if it succeeds. A department with active employees assigned cannot be deleted. To keep its history, deactivate it instead.`
        }
        confirmLabel="Delete"
        danger
        busy={busy}
        onConfirm={handleDelete}
        onCancel={() => {
          setDeleteTarget(null);
          setDeleteError(null);
        }}
      />
    </div>
  );
}

interface Option {
  id: string;
  label: string;
}

function DepartmentForm({
  initial,
  people,
  onDone,
  onCancel,
}: {
  initial: Department | null;
  people: Option[];
  onDone: () => void;
  onCancel: () => void;
}) {
  const { notify } = useToast();
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [code, setCode] = useState(initial?.code ?? "");
  const [parentId, setParentId] = useState(initial?.parent_id ?? "");
  const [headId, setHeadId] = useState(initial?.head_employee_id ?? "");
  const [deputyId, setDeputyId] = useState(initial?.deputy_head_employee_id ?? "");
  const [costCentre, setCostCentre] = useState(initial?.cost_centre ?? "");
  const [limitText, setLimitText] = useState(initial?.headcount_limit ? String(initial.headcount_limit) : "");
  const [clearance, setClearance] = useState(initial?.clearance_function ?? "");
  const parents = useQuery({
    queryKey: ["departments", "all-for-parent"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  /** Only the fields that changed (edit) or were filled in (create) are sent. */
  function extras(): DepartmentUpdateInput {
    const out: DepartmentUpdateInput = {};
    const limit = limitText.trim() ? Number(limitText) : null;
    const pairs: [keyof DepartmentUpdateInput, string | number | null, unknown][] = [
      ["head_employee_id", headId || null, initial?.head_employee_id ?? null],
      ["deputy_head_employee_id", deputyId || null, initial?.deputy_head_employee_id ?? null],
      ["cost_centre", costCentre.trim() || null, initial?.cost_centre ?? null],
      ["headcount_limit", limit, initial?.headcount_limit ?? null],
      ["clearance_function", clearance || null, initial?.clearance_function ?? null],
    ];
    for (const [key, value, before] of pairs) {
      if (value !== before) Object.assign(out, { [key]: value });
    }
    return out;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setFieldError(null);

    const parsed = departmentFormSchema.safeParse({ name, description });
    if (!parsed.success) {
      setFieldError(parsed.error.issues[0]?.message ?? "Invalid input");
      return;
    }
    if (limitText.trim() && !(Number.isInteger(Number(limitText)) && Number(limitText) > 0)) {
      setError("Headcount limit must be a whole number above 0.");
      return;
    }

    setSubmitting(true);
    try {
      if (initial) {
        await updateDepartment(initial.id, {
          name: parsed.data.name,
          description: parsed.data.description || null,
          ...(code.trim() !== (initial.code ?? "") ? { code: code.trim() || null } : {}),
          ...(parentId !== (initial.parent_id ?? "") ? { parent_id: parentId || null } : {}),
          ...extras(),
        });
        notify("Department updated.");
      } else {
        await createDepartment({
          name: parsed.data.name,
          description: parsed.data.description || undefined,
          ...(code.trim() ? { code: code.trim() } : {}),
          ...(parentId ? { parent_id: parentId } : {}),
          ...extras(),
        });
        notify("Department created.");
      }
      onDone();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="card stack mb-4" onSubmit={handleSubmit} style={{ maxWidth: 640 }}>
      {error && <div className="alert alert-error">{error}</div>}
      <div className={"field" + (fieldError ? " has-error" : "")}>
        <label>Name</label>
        <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        {fieldError && <span className="field-error">{fieldError}</span>}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="field">
          <label htmlFor="dept-code">Code</label>
          <input id="dept-code" value={code} maxLength={20} onChange={(e) => setCode(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="dept-parent">Part of</label>
          <select id="dept-parent" value={parentId} onChange={(e) => setParentId(e.target.value)}>
            <option value="">No parent (top level)</option>
            {(parents.data?.items ?? [])
              .filter((d) => d.id !== initial?.id && d.is_active !== false)
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="dept-head">Head</label>
          <select id="dept-head" value={headId} onChange={(e) => setHeadId(e.target.value)}>
            <option value="">No head</option>
            {people.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="dept-deputy">Deputy head</label>
          <select id="dept-deputy" value={deputyId} onChange={(e) => setDeputyId(e.target.value)}>
            <option value="">No deputy</option>
            {people
              .filter((p) => p.id !== headId)
              .map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="dept-cost-centre">Cost centre</label>
          <input
            id="dept-cost-centre"
            value={costCentre}
            maxLength={30}
            onChange={(e) => setCostCentre(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="dept-limit">Headcount limit</label>
          <input
            id="dept-limit"
            inputMode="numeric"
            placeholder="No limit"
            value={limitText}
            onChange={(e) => setLimitText(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="dept-clearance">Signs off exits for</label>
          <select id="dept-clearance" value={clearance} onChange={(e) => setClearance(e.target.value as typeof clearance)}>
            <option value="">Nothing</option>
            {Object.entries(CLEARANCE_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label} clearance
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="field">
        <label>Description</label>
        <textarea rows={2} value={description ?? ""} onChange={(e) => setDescription(e.target.value)} />
      </div>
      <p className="text-xs text-slate-500">
        The deputy head can approve wherever an approval flow asks the department head. Whether heads see their
        whole department is a company rule in Settings → Department rules.
      </p>
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? "Saving…" : initial ? "Save changes" : "Create department"}
        </button>
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
