import { Fragment, useEffect, useRef } from "react";
import { MessageItem } from "./MessageItem";
import type { ChatMessageItem, ChatPerson } from "../api";

const GROUP_MS = 5 * 60_000;

function dayKey(iso: string): string {
  return new Date(iso).toDateString();
}

function dayLabel(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === yesterday.toDateString()) return "Yesterday";
  return d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

/**
 * The conversation: date separators, messages grouped by sender when consecutive, and a
 * "New messages" marker before the first message the person had not read when they
 * opened the thread. Opening jumps to that marker, or to the end when all is read.
 */
export function MessageList({
  messages,
  myId,
  members,
  unreadFrom,
  typing,
  onEdit,
  onDelete,
}: {
  messages: ChatMessageItem[];
  myId: string | null;
  members: ChatPerson[];
  /** Messages created after this were unread when the thread was opened; null: never
   * read; undefined: draw no marker. */
  unreadFrom: string | null | undefined;
  typing: string[];
  onEdit: (message: ChatMessageItem, body: string) => Promise<unknown>;
  onDelete: (message: ChatMessageItem) => void;
}) {
  const marker = useRef<HTMLLIElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const jumped = useRef(false);

  const firstUnread =
    unreadFrom === undefined
      ? undefined
      : unreadFrom
    ? messages.find((m) => m.sender_employee_id !== myId && m.created_at > unreadFrom)?.id
    : messages.find((m) => m.sender_employee_id !== myId)?.id;

  useEffect(() => {
    if (messages.length === 0) return;
    const target = !jumped.current && marker.current ? marker.current : end.current;
    target?.scrollIntoView?.({ block: jumped.current ? "end" : "start" });
    jumped.current = true;
  }, [messages.length]);

  if (messages.length === 0) {
    return (
      <div className="flex-1 flex items-center justify-center text-body text-text-muted">
        No messages yet. Say hello 👋
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto" aria-live="polite">
      <ol aria-label="Messages" className="list-none m-0 p-0 pb-3">
        {messages.map((m, i) => {
          const prev = messages[i - 1];
          const newDay = !prev || dayKey(prev.created_at) !== dayKey(m.created_at);
          const isMarker = unreadFrom !== undefined && m.id === firstUnread;
          const grouped =
            !newDay &&
            !isMarker &&
            prev?.sender_employee_id === m.sender_employee_id &&
            new Date(m.created_at).getTime() - new Date(prev.created_at).getTime() < GROUP_MS;
          return (
            <Fragment key={m.id}>
              {newDay && (
                <li role="separator" className="flex items-center gap-3 px-4 pt-4 pb-1">
                  <span className="h-px flex-1 bg-border" />
                  <span className="text-caption font-medium text-text-muted">{dayLabel(m.created_at)}</span>
                  <span className="h-px flex-1 bg-border" />
                </li>
              )}
              {isMarker && (
                <li ref={marker} role="separator" aria-label="New messages" className="flex items-center gap-3 px-4 pt-3">
                  <span className="h-px flex-1 bg-danger" />
                  <span className="text-caption font-semibold text-danger">New messages</span>
                  <span className="h-px flex-1 bg-danger" />
                </li>
              )}
              <MessageItem
                message={m}
                grouped={grouped}
                mine={m.sender_employee_id === myId}
                members={members}
                onEdit={(body) => onEdit(m, body)}
                onDelete={() => onDelete(m)}
              />
            </Fragment>
          );
        })}
      </ol>
      {typing.length > 0 && (
        <p role="status" className="m-0 px-4 pb-2 text-caption italic text-text-muted">
          {typing.join(", ")} {typing.length === 1 ? "is" : "are"} typing…
        </p>
      )}
      <div ref={end} />
    </div>
  );
}
