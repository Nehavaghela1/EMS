import { useEffect, useState } from "react";
import { PageHeader } from "../../../shared/components/PageHeader";
import { parseApiError } from "../../../shared/api/errors";
import { useHasRole } from "../../../shared/hooks/useRole";
import { listDepartments, listGroups, type Department, type GroupListItem } from "../../hr/api";
import { createAnnouncement } from "../api";

/**
 * Post an announcement (phase 3, package 3.3). The audience is everyone (or one role),
 * a department, or a group. HR level may choose any of them; a manager posts to their
 * own department or one they head (the server decides which).
 */

type Audience = "everyone" | "department" | "group";

const ROLES = [
  { value: "all", label: "Everyone" },
  { value: "employee", label: "Employees" },
  { value: "manager", label: "Managers" },
  { value: "hr_admin", label: "HR admins" },
];

export function PostAnnouncementPage() {
  // Left on role: the server allows company-wide and any-group posts by role
  // (platform/service.py, HR_LEVEL_ROLES); no key separates HR from a manager here.
  const isHr = useHasRole("hr_admin");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [audience, setAudience] = useState<Audience>(isHr ? "everyone" : "department");
  const [role, setRole] = useState("all");
  const [departmentId, setDepartmentId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [departments, setDepartments] = useState<Department[]>([]);
  const [groups, setGroups] = useState<GroupListItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listDepartments({ limit: 100 })
      .then((page) => setDepartments(page.items))
      .catch(() => setDepartments([]));
    if (isHr) {
      listGroups()
        .then((list) => setGroups(list.filter((g) => !g.is_system)))
        .catch(() => setGroups([]));
    }
  }, [isHr]);

  const ready =
    title.trim() !== "" &&
    content.trim() !== "" &&
    (audience !== "department" || departmentId !== "") &&
    (audience !== "group" || groupId !== "");

  async function post() {
    setBusy(true);
    setError(null);
    setStatus(null);
    try {
      await createAnnouncement({
        title: title.trim(),
        content: content.trim(),
        target_role: audience === "everyone" ? role : "all",
        department_id: audience === "department" ? departmentId : null,
        group_id: audience === "group" ? groupId : null,
      });
      setTitle("");
      setContent("");
      setStatus("Announcement posted.");
    } catch (err: unknown) {
      setError(parseApiError(err).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="sticky top-0 z-10 bg-white border-b border-slate-200">
        <PageHeader
          title="Post announcement"
          action={
            <button
              type="button"
              onClick={post}
              disabled={!ready || busy}
              className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-md disabled:opacity-50"
            >
              {busy ? "Posting…" : "Post"}
            </button>
          }
        />
      </div>
      <div className="px-8 py-6 flex-1 overflow-auto max-w-3xl">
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
        <section aria-labelledby="ann-message" className="mb-8">
          <h2 id="ann-message" className="text-base font-semibold text-slate-900">
            Content
          </h2>
          <p className="text-sm text-slate-500 mb-3">What people will read on their dashboard.</p>
          <label htmlFor="ann-title" className="block text-sm text-slate-800 mb-1">
            Title
          </label>
          <input
            id="ann-title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={255}
            className="border border-slate-300 rounded px-2 py-1 text-sm w-full mb-3"
          />
          <label htmlFor="ann-content" className="block text-sm text-slate-800 mb-1">
            Message
          </label>
          <textarea
            id="ann-content"
            value={content}
            onChange={(e) => setContent(e.target.value)}
            rows={5}
            className="border border-slate-300 rounded px-2 py-1 text-sm w-full"
          />
        </section>

        <section aria-labelledby="ann-audience" className="mb-8">
          <h2 id="ann-audience" className="text-base font-semibold text-slate-900">
            Audience
          </h2>
          <p className="text-sm text-slate-500 mb-3">Who sees this announcement.</p>
          <label htmlFor="ann-audience-kind" className="block text-sm text-slate-800 mb-1">
            Send to
          </label>
          <select
            id="ann-audience-kind"
            value={audience}
            onChange={(e) => setAudience(e.target.value as Audience)}
            className="border border-slate-300 rounded px-2 py-1 text-sm mb-3"
          >
            {isHr && <option value="everyone">Everyone, or one role</option>}
            <option value="department">A department</option>
            {isHr && <option value="group">A group</option>}
          </select>

          {audience === "everyone" && (
            <>
              <label htmlFor="ann-role" className="block text-sm text-slate-800 mb-1">
                Role
              </label>
              <select
                id="ann-role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="border border-slate-300 rounded px-2 py-1 text-sm"
              >
                {ROLES.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </>
          )}
          {audience === "department" && (
            <>
              <label htmlFor="ann-department" className="block text-sm text-slate-800 mb-1">
                Department
              </label>
              <select
                id="ann-department"
                value={departmentId}
                onChange={(e) => setDepartmentId(e.target.value)}
                className="border border-slate-300 rounded px-2 py-1 text-sm"
              >
                <option value="">Choose a department…</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </>
          )}
          {audience === "group" && (
            <>
              <label htmlFor="ann-group" className="block text-sm text-slate-800 mb-1">
                Group
              </label>
              <select
                id="ann-group"
                value={groupId}
                onChange={(e) => setGroupId(e.target.value)}
                className="border border-slate-300 rounded px-2 py-1 text-sm"
              >
                <option value="">Choose a group…</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.member_count})
                  </option>
                ))}
              </select>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
