import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Avatar } from "./Avatar";
import { listChatPeople, type ChatPerson, type ChatThreadItem } from "../api";

/**
 * Right column: who is in the conversation. In a group (9A G2) its manager — the
 * creator, or whoever took over when they left — can add and remove people, and any
 * member can leave. The server decides who may do what; these controls only show
 * where the server would allow them.
 */
export function MemberPanel({
  thread,
  myId,
  onAdd,
  onRemove,
  onLeave,
}: {
  thread: ChatThreadItem;
  myId: string | null;
  onAdd: (ids: string[]) => void;
  onRemove: (employeeId: string) => void;
  onLeave: () => void;
}) {
  const members = thread.members;
  const isGroup = thread.kind === "group";
  const manages = isGroup && !!myId && thread.created_by === myId;
  const [adding, setAdding] = useState(false);
  const [who, setWho] = useState("");
  const people = useQuery({
    queryKey: ["chat", "people", who],
    queryFn: () => listChatPeople(who.trim() || undefined),
    enabled: adding,
  });
  const inGroup = new Set(members.map((m) => m.employee_id));
  const candidates: ChatPerson[] = (people.data ?? []).filter((p) => !inGroup.has(p.employee_id));

  return (
    <aside aria-label="Members" className="hidden w-60 shrink-0 flex-col border-l border-border bg-surface lg:flex">
      <h2 className="m-0 border-b border-border px-4 py-3 text-label font-semibold text-text-secondary">
        Members · {members.length}
      </h2>
      <ul className="m-0 flex-1 list-none overflow-y-auto p-2">
        {members.map((m) => (
          <li key={m.employee_id} className="flex items-center gap-2 rounded-control px-2 py-1.5 text-body">
            <Avatar name={m.name} url={m.avatar_url} seed={m.employee_id} size="sm" />
            <span className="min-w-0 flex-1 truncate">{m.name}</span>
            {m.employee_id === myId && <span className="text-caption text-text-muted">(you)</span>}
            {manages && m.employee_id !== myId && (
              <button
                type="button"
                onClick={() => onRemove(m.employee_id)}
                aria-label={`Remove ${m.name}`}
                className="rounded-control px-1.5 text-caption text-danger hover:bg-danger-bg"
              >
                Remove
              </button>
            )}
          </li>
        ))}
      </ul>
      {isGroup && (
        <div className="flex flex-col gap-2 border-t border-border p-3">
          {manages && (
            <>
              <button
                type="button"
                onClick={() => setAdding((a) => !a)}
                aria-expanded={adding}
                className="rounded-control border border-border px-3 py-1.5 text-label hover:bg-surface-subtle"
              >
                Add people
              </button>
              {adding && (
                <div className="rounded-card border border-border bg-surface-subtle p-2">
                  <input
                    type="search"
                    aria-label="Find people to add"
                    placeholder="Find people to add"
                    value={who}
                    onChange={(e) => setWho(e.target.value)}
                    className="w-full rounded-control border border-border bg-surface px-2 py-1 text-body"
                  />
                  <ul aria-label="People to add" className="m-0 mt-2 max-h-48 list-none overflow-y-auto p-0">
                    {candidates.map((p) => (
                      <li key={p.employee_id}>
                        <button
                          type="button"
                          onClick={() => {
                            onAdd([p.employee_id]);
                            setAdding(false);
                            setWho("");
                          }}
                          className="flex w-full items-center gap-2 rounded-control px-2 py-1 text-left text-body hover:bg-surface"
                        >
                          <Avatar name={p.name} url={p.avatar_url} seed={p.employee_id} size="sm" />
                          {p.name}
                        </button>
                      </li>
                    ))}
                    {people.isSuccess && candidates.length === 0 && (
                      <li className="px-2 py-1 text-caption text-text-muted">Nobody else to add.</li>
                    )}
                  </ul>
                </div>
              )}
            </>
          )}
          <button
            type="button"
            onClick={onLeave}
            className="rounded-control border border-danger px-3 py-1.5 text-label text-danger hover:bg-danger-bg"
          >
            Leave group
          </button>
        </div>
      )}
    </aside>
  );
}
