import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, DataTable, FormRow, Select, type DataTableColumn } from "../../../shared/ui";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import { parseApiError } from "../../../shared/api/errors";
import { formatDate } from "../../../shared/utils/date";
import { useCan } from "../../../app/useCan";
import { listDepartments, listPeopleList } from "../../hr/api";
import {
  OWNER_ROLE_LABELS,
  createTaskTemplate,
  deleteTaskTemplate,
  listOnboardingTasks,
  listTaskTemplates,
  setOnboardingTaskStatus,
  updateTaskTemplate,
  type CandidateTask,
  type OwnerRole,
  type TaskStatus,
  type TaskTemplate,
  type TaskTemplateInput,
  type TaskTrigger,
} from "../api";
import { OnboardingNav } from "../components/OnboardingNav";

/**
 * Package 21 (O19): the onboarding tasks still open, and the checklist they are made
 * from. Each checklist task has an owner by role, a due date offset from the joining
 * date, whether it blocks conversion, and when it is created (on invite or conversion).
 */

const TASK_STATUSES: TaskStatus[] = ["open", "done", "skipped"];
const TASK_STATUS_LABELS: Record<TaskStatus, string> = { open: "Open", done: "Done", skipped: "Skipped" };
const OWNER_ROLES = Object.keys(OWNER_ROLE_LABELS) as OwnerRole[];
const TRIGGER_LABELS: Record<TaskTrigger, string> = { invite: "When invited", conversion: "When converted" };

const EMPTY: TaskTemplateInput = {
  title: "",
  description: "",
  owner_role: "hr",
  due_offset_days: 0,
  blocks_conversion: false,
  trigger: "invite",
  department_id: null,
  designation_id: null,
  sort_order: 0,
  is_active: true,
};

function offsetLabel(days: number): string {
  if (days === 0) return "On the joining date";
  const n = Math.abs(days);
  return `${n} ${n === 1 ? "day" : "days"} ${days < 0 ? "before" : "after"} joining`;
}

function TaskTemplateForm({
  initial,
  id,
  onDone,
  onCancel,
}: {
  initial: TaskTemplateInput;
  id: string | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const [form, setForm] = useState<TaskTemplateInput>(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const departments = useQuery({
    queryKey: ["departments", "all-for-form"],
    queryFn: () => listDepartments({ page: 1, limit: 100 }),
  });
  const designations = useQuery({ queryKey: ["people-lists", "designations"], queryFn: () => listPeopleList("designations") });

  async function save() {
    setError(null);
    if (!form.title.trim()) {
      setError("A title is required.");
      return;
    }
    setBusy(true);
    try {
      const input: TaskTemplateInput = {
        ...form,
        title: form.title.trim(),
        description: form.description?.trim() ? form.description.trim() : null,
        department_id: form.department_id || null,
        designation_id: form.designation_id || null,
      };
      if (id) await updateTaskTemplate(id, input);
      else await createTaskTemplate(input);
      onDone();
    } catch (err) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={id ? `Edit ${initial.title}` : "New checklist task"}>
      <FormRow label="Title" htmlFor="tt-title" required>
        <input id="tt-title" className="input" value={form.title} maxLength={200} onChange={(e) => setForm({ ...form, title: e.target.value })} />
      </FormRow>
      <FormRow label="Description" htmlFor="tt-description">
        <textarea id="tt-description" className="input" value={form.description ?? ""} maxLength={1000} onChange={(e) => setForm({ ...form, description: e.target.value })} />
      </FormRow>
      <FormRow label="Owner" htmlFor="tt-owner">
        <Select id="tt-owner" value={form.owner_role} onChange={(e) => setForm({ ...form, owner_role: e.target.value as OwnerRole })}>
          {OWNER_ROLES.map((r) => (
            <option key={r} value={r}>
              {OWNER_ROLE_LABELS[r]}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Due (days from joining)" htmlFor="tt-offset" helpText="Negative is before the joining date.">
        <input
          id="tt-offset"
          type="number"
          className="input"
          min={-365}
          max={365}
          value={form.due_offset_days}
          onChange={(e) => setForm({ ...form, due_offset_days: Number(e.target.value) })}
        />
      </FormRow>
      <FormRow label="Created" htmlFor="tt-trigger">
        <Select id="tt-trigger" value={form.trigger} onChange={(e) => setForm({ ...form, trigger: e.target.value as TaskTrigger })}>
          {(Object.keys(TRIGGER_LABELS) as TaskTrigger[]).map((t) => (
            <option key={t} value={t}>
              {TRIGGER_LABELS[t]}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Only for department" htmlFor="tt-department">
        <Select id="tt-department" value={form.department_id ?? ""} onChange={(e) => setForm({ ...form, department_id: e.target.value || null })}>
          <option value="">Every department</option>
          {(departments.data?.items ?? []).map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Only for designation" htmlFor="tt-designation">
        <Select id="tt-designation" value={form.designation_id ?? ""} onChange={(e) => setForm({ ...form, designation_id: e.target.value || null })}>
          <option value="">Every designation</option>
          {(designations.data ?? []).filter((d) => d.is_active).map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </FormRow>
      <FormRow label="Order" htmlFor="tt-order">
        <input
          id="tt-order"
          type="number"
          className="input"
          min={0}
          max={10000}
          value={form.sort_order ?? 0}
          onChange={(e) => setForm({ ...form, sort_order: Number(e.target.value) })}
        />
      </FormRow>
      <label className="flex items-center gap-2 text-label">
        <input type="checkbox" checked={form.blocks_conversion} onChange={(e) => setForm({ ...form, blocks_conversion: e.target.checked })} />
        Blocks conversion while open
      </label>
      <label className="flex items-center gap-2 text-label">
        <input type="checkbox" checked={form.is_active ?? true} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        In use
      </label>
      {error && (
        <p role="alert" className="m-0 text-caption text-danger">
          {error}
        </p>
      )}
      <div className="flex gap-2 justify-end">
        <Button variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button variant="primary" onClick={() => void save()} disabled={busy}>
          {busy ? "Saving…" : "Save task"}
        </Button>
      </div>
    </Card>
  );
}

function ChecklistSection() {
  const queryClient = useQueryClient();
  const canConfigure = useCan("hr.onboarding_setup", "configure", "company");
  const templates = useQuery({ queryKey: ["onboarding", "task-templates"], queryFn: listTaskTemplates });
  const [editing, setEditing] = useState<{ id: string | null; initial: TaskTemplateInput } | null>(null);
  const [deleting, setDeleting] = useState<TaskTemplate | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["onboarding", "task-templates"] });

  const columns: DataTableColumn<TaskTemplate>[] = [
    { key: "title", header: "Task", render: (t) => t.title },
    { key: "owner", header: "Owner", render: (t) => OWNER_ROLE_LABELS[t.owner_role] },
    { key: "due", header: "Due", render: (t) => offsetLabel(t.due_offset_days) },
    { key: "trigger", header: "Created", render: (t) => TRIGGER_LABELS[t.trigger] },
    { key: "blocks", header: "Blocks conversion", render: (t) => (t.blocks_conversion ? "Yes" : "No") },
    { key: "active", header: "In use", render: (t) => (t.is_active ? "Yes" : "No") },
    {
      key: "actions",
      header: "",
      render: (t) =>
        canConfigure ? (
          <div className="flex gap-2">
            <Button
              size="sm"
              onClick={() =>
                setEditing({
                  id: t.id,
                  initial: {
                    title: t.title,
                    description: t.description,
                    owner_role: t.owner_role,
                    due_offset_days: t.due_offset_days,
                    blocks_conversion: t.blocks_conversion,
                    trigger: t.trigger,
                    department_id: t.department_id,
                    designation_id: t.designation_id,
                    sort_order: t.sort_order,
                    is_active: t.is_active,
                  },
                })
              }
            >
              Edit
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setDeleting(t)}>
              Delete
            </Button>
          </div>
        ) : null,
    },
  ];

  return (
    <>
      <Card
        title="Onboarding checklist"
        description="Tasks created for each candidate when they are invited or converted."
        actions={
          canConfigure && !editing ? (
            <Button size="sm" variant="primary" onClick={() => setEditing({ id: null, initial: EMPTY })}>
              New checklist task
            </Button>
          ) : null
        }
      >
        {error && (
          <p role="alert" className="m-0 text-caption text-danger">
            {error}
          </p>
        )}
        {templates.isError ? (
          <p role="alert">{parseApiError(templates.error).message}</p>
        ) : (
          <DataTable columns={columns} rows={templates.data ?? []} rowKey={(t) => t.id} emptyTitle="No checklist tasks yet" />
        )}
      </Card>
      {editing && (
        <TaskTemplateForm
          key={editing.id ?? "new"}
          id={editing.id}
          initial={editing.initial}
          onCancel={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            void refresh();
          }}
        />
      )}
      <ConfirmDialog
        open={deleting !== null}
        title="Delete checklist task"
        message={`Delete "${deleting?.title ?? ""}" from the checklist? New candidates will no longer get it.`}
        confirmLabel="Delete"
        danger
        onConfirm={() => {
          const target = deleting;
          setDeleting(null);
          if (target)
            void deleteTaskTemplate(target.id)
              .then(refresh)
              .catch((err) => setError(parseApiError(err).message));
        }}
        onCancel={() => setDeleting(null)}
      />
    </>
  );
}

export function OnboardingTasksPage() {
  const queryClient = useQueryClient();
  // A manager ticks their own manager tasks on the candidate's record, where the server
  // says whose team the candidate joins; here the status is changed by HR only.
  const canSeeChecklist = useCan("hr.onboarding_setup", "view", "company");
  const tasks = useQuery({ queryKey: ["onboarding", "tasks", "open"], queryFn: () => listOnboardingTasks("open") });
  const [error, setError] = useState<string | null>(null);

  const columns: DataTableColumn<CandidateTask>[] = [
    {
      key: "candidate",
      header: "Candidate",
      render: (t) => <Link to={`/employees/onboarding/${t.candidate_id}`}>{t.candidate_name}</Link>,
    },
    { key: "title", header: "Task", render: (t) => t.title },
    { key: "owner", header: "Owner", render: (t) => OWNER_ROLE_LABELS[t.owner_role] },
    { key: "due", header: "Due", render: (t) => formatDate(t.due_date) },
    { key: "blocks", header: "Blocks conversion", render: (t) => (t.blocks_conversion ? "Yes" : "No") },
    {
      key: "status",
      header: "Status",
      render: (t) =>
        t.can_update ? (
          <Select
            aria-label={`Status of ${t.title} for ${t.candidate_name}`}
            value={t.status}
            onChange={(e) =>
              void setOnboardingTaskStatus(t.id, e.target.value as TaskStatus)
                .then(() => queryClient.invalidateQueries({ queryKey: ["onboarding"] }))
                .catch((err) => setError(parseApiError(err).message))
            }
          >
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {TASK_STATUS_LABELS[s]}
              </option>
            ))}
          </Select>
        ) : (
          TASK_STATUS_LABELS[t.status]
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <OnboardingNav />
      <Card title="Open onboarding tasks">
        {error && (
          <p role="alert" className="m-0 text-caption text-danger">
            {error}
          </p>
        )}
        {tasks.isError ? (
          <p role="alert">{parseApiError(tasks.error).message}</p>
        ) : tasks.isLoading ? (
          <p aria-busy="true">Loading tasks…</p>
        ) : (
          <DataTable columns={columns} rows={tasks.data ?? []} rowKey={(t) => t.id} emptyTitle="No open onboarding tasks" />
        )}
      </Card>
      {canSeeChecklist && <ChecklistSection />}
    </div>
  );
}
