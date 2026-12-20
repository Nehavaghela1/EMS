import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Avatar } from "./Avatar";
import { listChatPeople, type ChatPerson, type ChatThreadItem } from "../api";

export function threadTitle(thread: ChatThreadItem, myId: string | null): string {
  if (thread.name) return thread.name;
  const others = thread.members.filter((m) => m.employee_id !== myId);
  return others.map((m) => m.name).join(", ") || "Just you";
}

export function threadFace(thread: ChatThreadItem, myId: string | null): ChatPerson | null {
  if (thread.kind !== "direct") return null;
  return thread.members.find((m) => m.employee_id !== myId) ?? null;
}

/**
 * Left column: the person's conversations with unread counts, searchable, and a "New
 * chat" search that offers only colleagues their directory access covers (GET
 * /chat/people decides that, not this page).
 */
export function ThreadList({
  threads,
  myId,
  activeId,
  onOpen,
  onStart,
  onStartGroup,
}: {
  threads: ChatThreadItem[];
  myId: string | null;
  activeId: string | null;
  onOpen: (id: string) => void;
  onStart: (person: ChatPerson) => void;
  onStartGroup?: (name: string, ids: string[]) => void;
}) {
  const [filter, setFilter] = useState("");
  const [starting, setStarting] = useState(false);
  const [who, setWho] = useState("");
  const [grouping, setGrouping] = useState(false);
  const [groupName, setGroupName] = useState("");
  const [picked, setPicked] = useState<ChatPerson[]>([]);
  const people = useQuery({
    queryKey: ["chat", "people", who],
    queryFn: () => listChatPeople(who.trim() || undefined),
    enabled: starting || grouping,
  });
  const togglePick = (p: ChatPerson) =>
    setPicked((cur) =>
      cur.some((x) => x.employee_id === p.employee_id)
        ? cur.filter((x) => x.employee_id !== p.employee_id)
        : [...cur, p],
    );
  const closeGroup = () => {
    setGrouping(false);
    setGroupName("");
    setPicked([]);
    setWho("");
  };

  const f = filter.trim().toLowerCase();
  const shown = threads.filter(
    (t) =>
      !f ||
      threadTitle(t, myId).toLowerCase().includes(f) ||
      (t.last_message_preview ?? "").toLowerCase().includes(f),
  );

  return (
    <aside aria-label="Conversations" className="flex w-72 shrink-0 flex-col border-r border-border bg-surface">
      <div className="flex flex-col gap-2 border-b border-border p-3">
        <div className="flex items-center gap-2">
          <input
            type="search"
            aria-label="Search conversations"
            placeholder="Search conversations"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="min-w-0 flex-1 rounded-control border border-border bg-surface-subtle px-3 py-1.5 text-body"
          />
          <button
            type="button"
            onClick={() => setStarting((s) => !s)}
            aria-expanded={starting}
            className="shrink-0 rounded-control bg-accent px-3 py-1.5 text-label font-medium text-white hover:bg-accent-hover"
          >
            New chat
          </button>
          {onStartGroup && (
            <button
              type="button"
              onClick={() => (grouping ? closeGroup() : (setGrouping(true), setStarting(false)))}
              aria-expanded={grouping}
              className="shrink-0 rounded-control border border-border px-3 py-1.5 text-label font-medium hover:bg-surface-subtle"
            >
              New group
            </button>
          )}
        </div>
        {grouping && onStartGroup && (
          <form
            aria-label="New group"
            onSubmit={(e) => {
              e.preventDefault();
              if (!groupName.trim() || picked.length === 0) return;
              onStartGroup(
                groupName.trim(),
                picked.map((p) => p.employee_id),
              );
              closeGroup();
            }}
            className="flex flex-col gap-2 rounded-card border border-border bg-surface-subtle p-2"
          >
            <input
              aria-label="Group name"
              placeholder="Group name"
              value={groupName}
              maxLength={200}
              onChange={(e) => setGroupName(e.target.value)}
              className="w-full rounded-control border border-border bg-surface px-3 py-1.5 text-body"
            />
            <input
              type="search"
              aria-label="Find people for the group"
              placeholder="Find people"
              value={who}
              onChange={(e) => setWho(e.target.value)}
              className="w-full rounded-control border border-border bg-surface px-3 py-1.5 text-body"
            />
            <ul aria-label="Group people" className="m-0 max-h-48 list-none overflow-y-auto p-0">
              {(people.data ?? []).map((p) => (
                <li key={p.employee_id}>
                  <label className="flex items-center gap-2 rounded-control px-2 py-1 text-body hover:bg-surface">
                    <input
                      type="checkbox"
                      checked={picked.some((x) => x.employee_id === p.employee_id)}
                      onChange={() => togglePick(p)}
                    />
                    {p.name}
                  </label>
                </li>
              ))}
            </ul>
            <button
              type="submit"
              disabled={!groupName.trim() || picked.length === 0}
              className="rounded-control bg-accent px-3 py-1.5 text-label font-medium text-white hover:bg-accent-hover disabled:opacity-50"
            >
              Create group{picked.length > 0 ? ` (${picked.length})` : ""}
            </button>
          </form>
        )}
        {starting && (
          <div className="rounded-card border border-border bg-surface-subtle p-2">
            <input
              type="search"
              aria-label="Find a colleague"
              placeholder="Find a colleague"
              value={who}
              autoFocus
              onChange={(e) => setWho(e.target.value)}
              className="w-full rounded-control border border-border bg-surface px-3 py-1.5 text-body"
            />
            <ul aria-label="Colleagues" className="m-0 mt-2 max-h-56 list-none overflow-y-auto p-0">
              {(people.data ?? []).map((p) => (
                <li key={p.employee_id}>
                  <button
                    type="button"
                    onClick={() => {
                      setStarting(false);
                      setWho("");
                      onStart(p);
                    }}
                    className="flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left text-body hover:bg-surface"
                  >
                    <Avatar name={p.name} url={p.avatar_url} seed={p.employee_id} size="sm" />
                    {p.name}
                  </button>
                </li>
              ))}
              {people.isSuccess && people.data.length === 0 && (
                <li className="px-2 py-1.5 text-caption text-text-muted">Nobody matches.</li>
              )}
            </ul>
          </div>
        )}
      </div>
      <ul className="m-0 flex-1 list-none overflow-y-auto p-1">
        {shown.map((t) => {
          const face = threadFace(t, myId);
          const title = threadTitle(t, myId);
          const active = t.id === activeId;
          return (
            <li key={t.id}>
              <button
                type="button"
                onClick={() => onOpen(t.id)}
                aria-current={active ? "true" : undefined}
                className={`flex w-full items-center gap-3 rounded-control px-3 py-2 text-left ${
                  active ? "bg-accent-bg" : "hover:bg-surface-subtle"
                }`}
              >
                <Avatar name={title} url={face?.avatar_url ?? null} seed={face?.employee_id ?? t.id} />
                <span className="min-w-0 flex-1">
                  <span
                    className={`block truncate text-body ${
                      t.unread_count > 0 ? "font-semibold text-text-primary" : "text-text-primary"
                    }`}
                  >
                    {title}
                  </span>
                  <span className="block truncate text-caption text-text-muted">
                    {t.last_message_preview ?? "No messages yet"}
                  </span>
                </span>
                {t.unread_count > 0 && (
                  <span
                    aria-label={`${t.unread_count} unread`}
                    className="min-w-5 rounded-full bg-danger px-1.5 text-center text-caption font-semibold text-white"
                  >
                    {t.unread_count}
                  </span>
                )}
              </button>
            </li>
          );
        })}
        {shown.length === 0 && (
          <li className="px-3 py-6 text-center text-caption text-text-muted">
            {threads.length === 0 ? "No conversations yet. Start one with New chat." : "No match."}
          </li>
        )}
      </ul>
    </aside>
  );
}
