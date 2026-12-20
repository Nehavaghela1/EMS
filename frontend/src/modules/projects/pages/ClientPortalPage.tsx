import { useEffect, useState } from "react";
import {
  clientPortalApi,
  type ClientMilestone,
  type ClientProject,
  type ClientTask,
} from "../api/clientPortalApi";

export function ClientPortalPage() {
  const [projects, setProjects] = useState<ClientProject[]>([]);
  const [selected, setSelected] = useState<ClientProject | null>(null);
  const [tasks, setTasks] = useState<ClientTask[]>([]);
  const [milestones, setMilestones] = useState<ClientMilestone[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    clientPortalApi
      .listProjects()
      .then((res) => {
        setProjects(res.data);
        if (res.data.length > 0) {
          setSelected(res.data[0]);
        }
      })
      .catch(() => setError("Unable to load client portal projects."));
  }, []);

  useEffect(() => {
    if (!selected) return;
    if (selected.modules.tasks) {
      clientPortalApi
        .listTasks(selected.id)
        .then((res) => setTasks(res.data))
        .catch(() => setTasks([]));
    } else {
      setTasks([]);
    }
    if (selected.modules.milestones) {
      clientPortalApi
        .listMilestones(selected.id)
        .then((res) => setMilestones(res.data))
        .catch(() => setMilestones([]));
    } else {
      setMilestones([]);
    }
  }, [selected]);

  return (
    <div className="p-6 space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Client Portal</h1>
        <p className="text-sm text-gray-500">
          External view of your assigned projects, tasks, and milestones.
        </p>
      </div>

      {error && <div className="p-3 rounded bg-red-50 text-red-700 text-sm">{error}</div>}

      {projects.length === 0 ? (
        <div className="border rounded-lg p-6 text-sm text-gray-500">
          No projects are currently shared with your account.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
          <div className="space-y-2">
            <h2 className="text-sm font-semibold text-gray-700">Projects</h2>
            {projects.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setSelected(p)}
                className={`w-full text-left px-3 py-2 rounded-md border text-sm ${
                  selected?.id === p.id
                    ? "bg-gray-900 text-white border-gray-900"
                    : "bg-white hover:bg-gray-50"
                }`}
              >
                <div className="font-medium">{p.name}</div>
                <div className="text-xs opacity-75">{p.status}</div>
              </button>
            ))}
          </div>

          {selected && (
            <div className="md:col-span-3 space-y-6">
              {selected.modules.tasks && (
                <div className="border rounded-lg overflow-hidden">
                  <div className="px-4 py-2 bg-gray-50 font-medium text-sm">
                    External Tasks ({tasks.length})
                  </div>
                  <table className="min-w-full text-sm">
                    <tbody>
                      {tasks.map((t) => (
                        <tr key={t.id} className="border-t">
                          <td className="px-4 py-2 font-medium">{t.title}</td>
                          <td className="px-4 py-2 text-gray-500">{t.status}</td>
                          <td className="px-4 py-2 text-gray-500">{t.priority}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {selected.modules.milestones && (
                <div className="border rounded-lg overflow-hidden">
                  <div className="px-4 py-2 bg-gray-50 font-medium text-sm">
                    Milestones ({milestones.length})
                  </div>
                  <table className="min-w-full text-sm">
                    <tbody>
                      {milestones.map((m) => (
                        <tr key={m.id} className="border-t">
                          <td className="px-4 py-2 font-medium">{m.title}</td>
                          <td className="px-4 py-2 text-gray-500">{m.status}</td>
                          <td className="px-4 py-2 text-right font-mono">
                            {m.completion_percentage}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
