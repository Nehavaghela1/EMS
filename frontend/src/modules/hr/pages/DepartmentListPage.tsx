import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "../../../shared/components/PageHeader";
import { DataTable, type DataTableColumn } from "../../../shared/components/DataTable";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { usePagination } from "../../../shared/hooks/usePagination";
import { parseApiError } from "../../../shared/api/errors";
import { useToast } from "../../../app/toast-context";
import { useAuth } from "../../../app/auth-context";
import {
  createDepartment,
  deleteDepartment,
  listDepartments,
  updateDepartment,
  type Department,
} from "../api";
import { departmentFormSchema } from "../schemas";
import { canGrant } from "../../../app/useCan";

export function DepartmentListPage() {
  const { user } = useAuth();
  const isAdmin = canGrant(user, "hr.departments", "configure", "company");
  const { page, limit, setPage } = usePagination();
  const [sort, setSort] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const { notify } = useToast();

  const departmentsQuery = useQuery({
    queryKey: ["departments", { page, limit }],
    queryFn: () => listDepartments({ page, limit }),
    placeholderData: (prev) => prev,
  });

  const [editing, setEditing] = useState<Department | "new" | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Department | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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

  const columns: DataTableColumn<Department>[] = [
    { key: "name", label: "Name", sortable: true, render: (d) => d.name },
    { key: "code", label: "Code", render: (d) => d.code ?? "—" },
    {
      key: "parent",
      label: "Part of",
      render: (d) => departmentsQuery.data?.items.find((x) => x.id === d.parent_id)?.name ?? "—",
    },
    { key: "description", label: "Description", render: (d) => d.description ?? "—" },
    {
      key: "employee_count",
      label: "Employees",
      render: (d) => (
        <span
          className={"badge " + (d.employee_count > 0 ? "badge-primary" : "badge-muted")}
          style={{ fontWeight: 600 }}
        >
          {d.employee_count} staff
        </span>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: "actions",
            label: "",
            render: (d: Department) => (
              <div className="row" style={{ alignItems: "center", gap: "6px" }}>
                <button className="btn btn-sm" onClick={() => setEditing(d)}>
                  Edit
                </button>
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

  return (
    <div>
      <PageHeader
        title="Departments & Teams"
        breadcrumb="Organization"
        action={
          isAdmin ? (
            <button className="btn btn-primary" onClick={() => setEditing("new")}>
              + New department
            </button>
          ) : undefined
        }
      />

      {editing && (
        <DepartmentForm
          initial={editing === "new" ? null : editing}
          onDone={async () => {
            setEditing(null);
            await refresh();
          }}
          onCancel={() => setEditing(null)}
        />
      )}

      <DataTable
        columns={columns}
        page={departmentsQuery.data}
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
          `This cannot be undone if it succeeds. A department with active employees assigned cannot be deleted.`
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

function DepartmentForm({
  initial,
  onDone,
  onCancel,
}: {
  initial: Department | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const { notify } = useToast();
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [code, setCode] = useState(initial?.code ?? "");
  const [parentId, setParentId] = useState(initial?.parent_id ?? "");
  const parents = useQuery({
    queryKey: ["departments", "all-for-parent"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setFieldError(null);

    const parsed = departmentFormSchema.safeParse({ name, description });
    if (!parsed.success) {
      setFieldError(parsed.error.issues[0]?.message ?? "Invalid input");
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
        });
        notify("Department updated.");
      } else {
        await createDepartment({
          name: parsed.data.name,
          description: parsed.data.description || undefined,
          ...(code.trim() ? { code: code.trim() } : {}),
          ...(parentId ? { parent_id: parentId } : {}),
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
    <form className="card stack mb-4" onSubmit={handleSubmit} style={{ maxWidth: 480 }}>
      {error && <div className="alert alert-error">{error}</div>}
      <div className={"field" + (fieldError ? " has-error" : "")}>
        <label>Name</label>
        <input value={name} onChange={(e) => setName(e.target.value)} autoFocus />
        {fieldError && <span className="field-error">{fieldError}</span>}
      </div>
      <div className="field">
        <label htmlFor="dept-code">Code</label>
        <input id="dept-code" value={code} maxLength={20} onChange={(e) => setCode(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="dept-parent">Part of</label>
        <select id="dept-parent" value={parentId} onChange={(e) => setParentId(e.target.value)}>
          <option value="">No parent (top level)</option>
          {(parents.data?.items ?? [])
            .filter((d) => d.id !== initial?.id)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
        </select>
      </div>
      <div className="field">
        <label>Description</label>
        <textarea rows={2} value={description ?? ""} onChange={(e) => setDescription(e.target.value)} />
      </div>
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
