import { useState } from "react";
import { Avatar } from "./Avatar";
import { AttachmentPreview } from "./AttachmentPreview";
import type { ChatMessageItem, ChatPerson } from "../api";

function timeOf(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** The body with each "@Name" of a mentioned member highlighted. */
function Body({ text, mentioned }: { text: string; mentioned: ChatPerson[] }) {
  if (mentioned.length === 0) return <>{text}</>;
  const names = mentioned.map((p) => p.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = text.split(new RegExp(`(@(?:${names.join("|")}))`, "g"));
  return (
    <>
      {parts.map((part, i) =>
        part.startsWith("@") && mentioned.some((p) => part === `@${p.name}`) ? (
          <span key={i} className="rounded px-0.5 bg-accent-bg text-accent font-medium">
            {part}
          </span>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

/**
 * One message. The first of a run from the same sender shows the avatar, name and time;
 * the rest sit under it. Your own messages can be edited and deleted ("edited" is shown).
 */
export function MessageItem({
  message,
  grouped,
  mine,
  members,
  onEdit,
  onDelete,
}: {
  message: ChatMessageItem;
  grouped: boolean;
  mine: boolean;
  members: ChatPerson[];
  onEdit: (body: string) => Promise<unknown>;
  onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.body);
  const name = message.sender_name ?? "Someone";
  const mentioned = members.filter((p) => message.mention_employee_ids.includes(p.employee_id));

  return (
    <li
      data-message-id={message.id}
      className={`group flex gap-3 px-4 ${grouped ? "pt-0.5" : "pt-3"} pb-0.5 hover:bg-surface-subtle`}
    >
      <div className="w-9 shrink-0">
        {!grouped && (
          <Avatar name={name} url={message.sender_avatar_url} seed={message.sender_employee_id} />
        )}
      </div>
      <div className="min-w-0 flex-1">
        {!grouped && (
          <div className="flex items-baseline gap-2">
            <span className={`text-body font-semibold ${mine ? "text-accent" : "text-text-primary"}`}>
              {name}
            </span>
            <time dateTime={message.created_at} className="text-caption text-text-muted">
              {timeOf(message.created_at)}
            </time>
          </div>
        )}
        {editing ? (
          <div className="flex flex-col gap-2 py-1">
            <textarea
              aria-label="Edit message"
              value={draft}
              maxLength={4000}
              onChange={(e) => setDraft(e.target.value)}
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body"
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={async () => {
                  if (!draft.trim()) return;
                  await onEdit(draft.trim());
                  setEditing(false);
                }}
                className="rounded-control bg-accent px-3 py-1 text-caption font-medium text-white"
              >
                Save
              </button>
              <button
                type="button"
                onClick={() => {
                  setDraft(message.body);
                  setEditing(false);
                }}
                className="rounded-control border border-border px-3 py-1 text-caption"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <p
            className={`m-0 whitespace-pre-wrap break-words text-body ${
              message.is_deleted ? "italic text-text-muted" : "text-text-primary"
            }`}
          >
            <Body text={message.body} mentioned={mentioned} />
            {message.edited_at && !message.is_deleted && (
              <span className="ml-1 text-caption text-text-muted">(edited)</span>
            )}
          </p>
        )}
        {message.attachments.length > 0 && (
          <div className="mt-1 flex flex-wrap gap-2">
            {message.attachments.map((a) => (
              <AttachmentPreview key={a.id} attachment={a} />
            ))}
          </div>
        )}
      </div>
      {mine && !message.is_deleted && !editing && (
        <div className="flex items-start gap-1 opacity-0 group-hover:opacity-100 focus-within:opacity-100">
          <button
            type="button"
            aria-label="Edit message"
            onClick={() => {
              setDraft(message.body);
              setEditing(true);
            }}
            className="rounded-control px-2 py-0.5 text-caption text-text-secondary hover:bg-surface"
          >
            Edit
          </button>
          <button
            type="button"
            aria-label="Delete message"
            onClick={onDelete}
            className="rounded-control px-2 py-0.5 text-caption text-danger hover:bg-danger-bg"
          >
            Delete
          </button>
        </div>
      )}
    </li>
  );
}
