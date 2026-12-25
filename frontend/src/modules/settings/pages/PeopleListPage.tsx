import { useEffect, useState, type DragEvent } from "react";
import { PageHeader, PageShell, Card, DataTable, Button, type DataTableColumn } from "../../../shared/ui";
import { parseApiError } from "../../../shared/api/errors";
import { useCan } from "../../../app/useCan";
import { PeopleCountLink, type PeopleFilter } from "../../../shared/components/PeopleCountLink";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";
import type { SavedViewEntity } from "../../../shared/api/savedViews";
import {
  createPeopleListItem,
  deletePeopleListItem,
  listPeopleList,
  reorderPeopleList,
  updatePeopleListItem,
  type EmploymentType,
  type PeopleListItem,
  type PeopleListKind,
} from "../../hr/api";

/**
 * Designations, grades and employment types (work prompt 24). Each list ships ticked;
 * the owner unticks what the company does not use, renames inline, drags to reorder
 * (or uses the arrows), and adds its own at the bottom. A row someone has cannot be
 * deleted, only unticked; the server enforces that and this screen only hides the
 * Delete button for it.
 */

/** The employee-list filter that opens the people behind each row's count. */
const FILTER_KEY: Record<PeopleListKind, keyof PeopleFilter> = {
  designations: "designation_id",
  grades: "grade_id",
  "employment-types": "employment_type_id",
};

const COPY: Record<PeopleListKind, { title: string; intro: string; noun: string }> = {
  designations: {
    title: "Designations",
    intro: "The job titles people can have. Untick the ones your company does not use.",
    noun: "designation",
  },
  grades: {
    title: "Grades",
    intro:
      "Grades in order, lowest first. The order matters: salary ranges and leave rules will read it.",
    noun: "grade",
  },
  "employment-types": {
    title: "Employment types",
    intro: "How people are employed. Each type says how payroll treats it.",
    noun: "employment type",
  },
};

/** The saved-view list each kind keeps its views under. */
const VIEW_ENTITY: Record<PeopleListKind, SavedViewEntity> = {
  designations: "designations",
  grades: "grades",
  "employment-types": "employment_types",
};

const CATEGORIES: { value: EmploymentType; label: string }[] = [
  { value: "full_time", label: "Paid as full time" },
  { value: "part_time", label: "Paid as part time" },
  { value: "contract", label: "Paid by the hour (contract)" },
  { value: "intern", label: "Paid as intern" },
  { value: "freelancer", label: "Paid by the hour (freelancer)" },
];

export function PeopleListPage({ kind }: { kind: PeopleListKind }) {
  const copy = COPY[kind];
  const canEdit = useCan("hr.people_lists", "configure", "company");
  const [rows, setRows] = useState<PeopleListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const [draft, setDraft] = useState({ name: "", code: "", category: "full_time" as EmploymentType });

  async function reload() {
    setRows(await listPeopleList(kind));
  }

  useEffect(() => {
    setRows(null);
    setError(null);
    reload().catch((err: unknown) => setError(parseApiError(err).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await reload();
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    }
  }

  function move(from: number, to: number) {
    if (!rows || to < 0 || to >= rows.length || from === to) return;
    const ids = rows.map((r) => r.id);
    const [id] = ids.splice(from, 1);
    ids.splice(to, 0, id);
    void act(() => reorderPeopleList(kind, ids));
  }

  function onDrop(e: DragEvent<HTMLDivElement>, index: number) {
    e.preventDefault();
    if (!rows || dragId === null) return;
    move(
      rows.findIndex((r) => r.id === dragId),
      index,
    );
    setDragId(null);
  }

  function saveName() {
    if (!editing) return;
    const name = editing.name.trim();
    const row = rows?.find((r) => r.id === editing.id);
    setEditing(null);
    if (!name || !row || name === row.name) return;
    void act(() => updatePeopleListItem(kind, row.id, { name }));
  }

  const needsCode = kind === "grades";
  const canAdd = draft.name.trim() !== "" && (!needsCode || draft.code.trim() !== "");

  const columns: DataTableColumn<PeopleListItem>[] = [
    {
      key: "active",
      header: "Use",
      render: (r) => (
        <div
          className="flex items-center gap-2"
          draggable={canEdit}
          onDragStart={() => setDragId(r.id)}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => onDrop(e, rows ? rows.indexOf(r) : 0)}
        >
          {canEdit && (
            <span aria-hidden="true" className="cursor-move text-text-muted">
              ⋮⋮
            </span>
          )}
          <input
            type="checkbox"
            aria-label={`Use ${r.name}`}
            checked={r.is_active}
            disabled={!canEdit}
            onChange={(e) => act(() => updatePeopleListItem(kind, r.id, { is_active: e.target.checked }))}
            className="h-4 w-4 rounded-control accent-accent cursor-pointer"
          />
        </div>
      ),
    },
    {
      key: "name",
      header: "Name",
      render: (r) =>
        editing?.id === r.id ? (
          <input
            aria-label={`Rename ${r.name}`}
            autoFocus
            value={editing.name}
            maxLength={150}
            onChange={(e) => setEditing({ id: r.id, name: e.target.value })}
            onBlur={saveName}
            onKeyDown={(e) => {
              if (e.key === "Enter") saveName();
              if (e.key === "Escape") setEditing(null);
            }}
            className="w-full border border-border-strong rounded-control px-2 py-1 text-body text-text-primary bg-surface"
          />
        ) : canEdit ? (
          <button
            type="button"
            title="Click to rename"
            onClick={() => setEditing({ id: r.id, name: r.name })}
            className={`text-left bg-transparent border-0 p-0 cursor-pointer text-body ${
              r.is_active ? "text-text-primary" : "text-text-muted line-through"
            }`}
          >
            {r.name}
          </button>
        ) : (
          <span className={r.is_active ? "text-text-primary" : "text-text-muted"}>{r.name}</span>
        ),
    },
    ...(kind === "grades"
      ? [
          {
            key: "code",
            header: "Code",
            render: (r: PeopleListItem) => <span className="text-text-muted">{r.code ?? "—"}</span>,
          },
        ]
      : []),
    ...(kind === "employment-types"
      ? [
          {
            key: "category",
            header: "Payroll treatment",
            render: (r: PeopleListItem) => (
              <span className="text-text-muted">
                {CATEGORIES.find((c) => c.value === r.category)?.label ?? "—"}
              </span>
            ),
          },
        ]
      : []),
    {
      key: "usage",
      header: "Usage",
      render: (r) =>
        r.in_use > 0 ? (
          <span className="text-caption text-text-muted">
            <PeopleCountLink count={r.in_use} filter={{ [FILTER_KEY[kind]]: r.id }}>
              {r.in_use} {r.in_use === 1 ? "user" : "users"}
            </PeopleCountLink>
          </span>
        ) : (
          <span className="text-caption text-text-muted">—</span>
        ),
    },
    ...(canEdit
      ? [
          {
            key: "actions",
            header: "Actions",
            align: "right" as const,
            render: (r: PeopleListItem, shown: number) => {
              // A view's conditions may hide rows: move by the row's place in the full list.
              const i = rows ? rows.indexOf(r) : shown;
              return (
                <div className="inline-flex items-center gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move ${r.name} up`}
                    disabled={i === 0}
                    onClick={() => move(i, i - 1)}
                  >
                    ↑
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-label={`Move ${r.name} down`}
                    disabled={!rows || i === rows.length - 1}
                    onClick={() => move(i, i + 1)}
                  >
                    ↓
                  </Button>
                  {r.in_use === 0 && (
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Delete ${r.name}`}
                      onClick={() => act(() => deletePeopleListItem(kind, r.id))}
                    >
                      Delete
                    </Button>
                  )}
                </div>
              );
            },
          },
        ]
      : []),
  ];

  const list = useListView({ entity: VIEW_ENTITY[kind], columns, rows: rows ?? undefined, rowKey: (r: PeopleListItem) => r.id });

  return (
    <PageShell>
      <PageHeader description={copy.intro} />
      {error && (
        <p role="alert" className="text-body text-danger bg-danger-bg border border-danger rounded-card px-4 py-3 m-0">
          {error}
        </p>
      )}
      <Card>
        <ListHeader list={list} />
        {rows === null ? (
          !error && <p className="text-body text-text-muted m-0">Loading…</p>
        ) : (
          <DataTable
            columns={list.columns}
            rows={list.rows}
            rowKey={(r) => r.id}
            layout={list.layout}
            onResize={list.setWidth}
            emptyTitle={`No ${copy.title.toLowerCase()} yet`}
            emptyDescription={`Add your first ${copy.noun} below.`}
          />
        )}
        {canEdit && rows !== null && (
          <form
            className="mt-4 flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (!canAdd) return;
              void act(async () => {
                await createPeopleListItem(kind, {
                  name: draft.name.trim(),
                  ...(needsCode ? { code: draft.code.trim() } : {}),
                  ...(kind === "employment-types" ? { category: draft.category } : {}),
                });
                setDraft({ name: "", code: "", category: "full_time" });
              });
            }}
          >
            <input
              aria-label={`New ${copy.noun} name`}
              value={draft.name}
              maxLength={150}
              onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))}
              placeholder={`Name of the ${copy.noun}`}
              className="flex-1 border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary"
            />
            {needsCode && (
              <input
                aria-label="New grade code"
                value={draft.code}
                maxLength={10}
                onChange={(e) => setDraft((d) => ({ ...d, code: e.target.value }))}
                placeholder="Code, e.g. L4"
                className="w-32 border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary"
              />
            )}
            {kind === "employment-types" && (
              <select
                aria-label="How payroll treats it"
                value={draft.category}
                onChange={(e) => setDraft((d) => ({ ...d, category: e.target.value as EmploymentType }))}
                className="border border-border-strong rounded-control px-3 py-2 text-body bg-surface text-text-primary"
              >
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            )}
            <Button type="submit" variant="primary" disabled={!canAdd}>
              + Add your own
            </Button>
          </form>
        )}
      </Card>
    </PageShell>
  );
}
