import { useState, type DragEvent } from "react";
import type { ProjectStatusItem } from "../api/projectsCoreApi";

export interface KanbanTaskCard {
  id: string;
  title: string;
  status: string;
  priority: string;
  assigned_to?: string | null;
  completion_pct: number;
}

interface Props {
  statuses: ProjectStatusItem[];
  tasks: KanbanTaskCard[];
  onTransition: (taskId: string, toStatus: string) => Promise<void>;
}

export function KanbanBoardView({ statuses, tasks, onTransition }: Props) {
  const [swimlaneBy, setSwimlaneBy] = useState<"none" | "priority">("none");
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const orderedStatuses = [...statuses].sort((a, b) => a.position - b.position);

  const handleDrop = async (e: DragEvent<HTMLDivElement>, toStatus: string) => {
    e.preventDefault();
    if (!draggingId) return;
    setError(null);
    try {
      await onTransition(draggingId, toStatus);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status transition refused");
    } finally {
      setDraggingId(null);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <label className="text-xs text-slate-600">
          Swimlanes:{" "}
          <select
            value={swimlaneBy}
            onChange={(e) => setSwimlaneBy(e.target.value as "none" | "priority")}
            className="rounded border px-2 py-1 text-xs"
          >
            <option value="none">None</option>
            <option value="priority">Priority</option>
          </select>
        </label>
      </div>
      {error && <div className="rounded bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
        {orderedStatuses.map((st) => {
          const colTasks = tasks.filter((t) => t.status === st.name);
          return (
            <div
              key={st.id}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => void handleDrop(e, st.name)}
              className="rounded-lg border bg-slate-50 p-3"
            >
              <div className="mb-2 flex items-center justify-between text-xs font-semibold">
                <span style={{ color: st.color }}>{st.name}</span>
                <span className="rounded bg-white px-1.5 py-0.5 text-slate-500">
                  {colTasks.length}
                </span>
              </div>
              <div className="space-y-2">
                {colTasks.map((t) => (
                  <div
                    key={t.id}
                    draggable
                    onDragStart={() => setDraggingId(t.id)}
                    className="cursor-grab rounded border bg-white p-2.5 text-sm shadow-sm"
                  >
                    <div className="font-medium">{t.title}</div>
                    <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                      <span>{t.priority}</span>
                      <span>{t.completion_pct}%</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
