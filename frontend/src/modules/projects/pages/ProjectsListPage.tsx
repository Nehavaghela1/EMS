import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchProjects, createProject, updateProject } from "../api";
import type { Project, ProjectStatus } from "../types";
import { useAuth } from "../../../app/auth-context";
import { useToast } from "../../../app/toast-context";
import { canGrant } from "../../../app/useCan";

import { PageHeader } from "../../../shared/components/PageHeader";
import { formatDate } from "../../../shared/utils/date";
import { useMoney } from "../../../shared/hooks/useMoney";
import { Button, DataTable, type DataTableColumn } from "../../../shared/ui";
import { ListHeader } from "../../../shared/components/ListHeader";
import { useListView } from "../../../shared/components/useListView";

export function ProjectsListPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [showModal, setShowModal] = useState(false);

  const [editingProjectId, setEditingProjectId] = useState<string | null>(null);

  // Form State
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [clientName, setClientName] = useState("");
  const [budget, setBudget] = useState("");
  const [startDate, setStartDate] = useState("");
  const [deadline, setDeadline] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<ProjectStatus>("active");
  const [submitting, setSubmitting] = useState(false);

  const { user } = useAuth();
  const { money, mark } = useMoney();
  const { notify } = useToast();
  const canManage = canGrant(user, "projects.projects", "operate", "team");

  async function loadProjects() {
    try {
      setLoading(true);
      const data = await fetchProjects(filterStatus === "all" ? undefined : filterStatus);
      setProjects(Array.isArray(data) ? data : (data as any)?.items || []);
    } catch (err: any) {
      notify(err?.response?.data?.error?.message || err?.message || "Failed to load projects", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadProjects();
  }, [filterStatus]);

  function openCreateModal() {
    setEditingProjectId(null);
    setName("");
    setCode("");
    setClientName("");
    setBudget("");
    setStartDate("");
    setDeadline("");
    setDescription("");
    setStatus("active");
    setShowModal(true);
  }

  function openEditModal(proj: Project) {
    setEditingProjectId(proj.id);
    setName(proj.name);
    setCode(proj.code);
    setClientName(proj.client_name || "");
    setBudget(proj.budget ? String(proj.budget) : "");
    setStartDate(proj.start_date ? proj.start_date.slice(0, 10) : "");
    setDeadline(proj.deadline ? proj.deadline.slice(0, 10) : "");
    setDescription(proj.description || "");
    setStatus(proj.status);
    setShowModal(true);
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!name || !code) {
      notify("Name and Code are required", "error");
      return;
    }
    try {
      setSubmitting(true);
      if (editingProjectId) {
        await updateProject(editingProjectId, {
          name,
          code,
          client_name: clientName || undefined,
          budget: budget ? parseFloat(budget) : undefined,
          start_date: startDate || undefined,
          deadline: deadline || undefined,
          description: description || undefined,
          status,
        });
        notify("Project updated successfully!", "success");
      } else {
        await createProject({
          name,
          code,
          client_name: clientName || undefined,
          budget: budget ? parseFloat(budget) : undefined,
          start_date: startDate || undefined,
          deadline: deadline || undefined,
          description: description || undefined,
          status,
        });
        notify("Project created successfully!", "success");
      }
      setShowModal(false);
      loadProjects();
    } catch (err: any) {
      notify(err?.response?.data?.error?.message || err?.message || "Failed to save project", "error");
    } finally {
      setSubmitting(false);
    }
  }

  const statusColors: Record<ProjectStatus, string> = {
    active: "badge-success",
    planning: "badge-muted",
    on_hold: "badge-warning",
    completed: "badge-primary",
    cancelled: "badge-danger",
  };

  const columns: DataTableColumn<Project>[] = [
    { key: "code", header: "Code", render: (p) => <span className="badge badge-muted">{p.code}</span> },
    {
      key: "name",
      header: "Project",
      render: (p) => (
        <Link to={`/projects/${p.id}`} className="font-semibold text-text-primary">
          {p.name}
        </Link>
      ),
    },
    { key: "company", header: "Company", render: (p) => p.company_name ?? "" },
    { key: "client", header: "Client", render: (p) => p.client_name ?? "" },
    {
      key: "status",
      header: "Status",
      render: (p) => <span className={`badge ${statusColors[p.status] || "badge-muted"}`}>{p.status.replace("_", " ")}</span>,
    },
    { key: "budget", header: "Budget", align: "right", render: (p) => (p.budget ? money(Number(p.budget)) : "N/A") },
    {
      key: "deadline",
      header: "Deadline",
      render: (p) => (p.deadline || p.end_date ? formatDate((p.deadline || p.end_date) as string) : "Unscheduled"),
    },
    { key: "description", header: "Description", render: (p) => p.description ?? "" },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (p) => (
        <div className="flex justify-end gap-2">
          <Link to={`/projects/${p.id}`} className="btn btn-secondary btn-sm">
            View Workspace →
          </Link>
          {canManage && (
            <Button size="sm" variant="ghost" onClick={() => openEditModal(p)} title="Edit Project">
              Edit
            </Button>
          )}
        </div>
      ),
    },
  ];

  const list = useListView({ entity: "projects", columns, rows: projects, rowKey: (p: Project) => p.id });

  return (
    <div>
      <PageHeader
        action={
          canManage ? (
            <button className="btn btn-primary" onClick={openCreateModal}>
              + Create Project
            </button>
          ) : undefined
        }
      />

      <div className="stack" style={{ gap: "1rem", marginBottom: "var(--space-5)" }}>

        <div className="tab-bar project-tab-bar-mobile">
          {(["all", "planning", "active", "on_hold", "completed", "cancelled"] as const).map((st) => (
            <button
              key={st}
              type="button"
              className={`tab-item ${filterStatus === st ? "active" : ""}`}
              onClick={() => setFilterStatus(st)}
            >
              {st === "all" ? "All Projects" : st.replace("_", " ").charAt(0).toUpperCase() + st.replace("_", " ").slice(1)}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <p className="text-muted">Loading projects...</p>
      ) : (
        <>
          <ListHeader list={list} />
          <DataTable
            columns={list.columns}
            rows={list.rows}
            rowKey={(p: Project) => p.id}
            layout={list.layout}
            onResize={list.setWidth}
            emptyTitle="No projects found for the selected company and filter."
          />
        </>
      )}

      {/* Create Modal */}
      {showModal && (
        <div className="modal-backdrop" onClick={() => setShowModal(false)}>
          <div className="modal" style={{ maxWidth: "540px", width: "100%" }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>{editingProjectId ? "Edit Project" : "+ Create New Project"}</h3>
              <button
                type="button"
                className="modal-close-btn"
                onClick={() => setShowModal(false)}
                title="Close"
              >
                ✕
              </button>
            </div>
            <form onSubmit={handleSave} className="stack gap-4">

              <div className="field">
                <label>Project Name *</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Mobile App Redesign"
                  required
                />
              </div>

              <div className="grid-2">
                <div className="field">
                  <label>Project Code *</label>
                  <input
                    type="text"
                    value={code}
                    onChange={(e) => setCode(e.target.value.toUpperCase())}
                    placeholder="e.g. MAP-01"
                    required
                  />
                </div>
                <div className="field">
                  <label>Status</label>
                  <select value={status} onChange={(e) => setStatus(e.target.value as ProjectStatus)}>
                    <option value="planning">Planning</option>
                    <option value="active">Active</option>
                    <option value="on_hold">On Hold</option>
                    <option value="completed">Completed</option>
                    <option value="cancelled">Cancelled</option>
                  </select>
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label>Client Name</label>
                  <input
                    type="text"
                    value={clientName}
                    onChange={(e) => setClientName(e.target.value)}
                    placeholder="Acme Corp"
                  />
                </div>
                <div className="field">
                  <label>Budget ({mark})</label>
                  <input
                    type="number"
                    step="0.01"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    placeholder="25000"
                  />
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label>Start Date</label>
                  <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
                </div>
                <div className="field">
                  <label>Deadline</label>
                  <input type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
                </div>
              </div>

              <div className="field">
                <label>Description</label>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Project scope and goals..."
                />
              </div>

              <div className="flex gap-2 justify-end mt-4">
                <button type="button" className="btn btn-ghost" onClick={() => setShowModal(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Saving..." : "Save"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
