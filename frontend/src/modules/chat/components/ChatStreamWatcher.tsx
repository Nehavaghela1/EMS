import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { canGrant } from "../../../app/useCan";
import { Avatar } from "./Avatar";
import { connectChatStream, onChatEvent, type ChatEvent } from "../stream";

type Incoming = Extract<ChatEvent, { type: "chat.message" }>;

const SHOWN_MS = 6000;

/**
 * Mounted once in the app shell. Holds the chat event stream open for the signed-in
 * person and pops a message card when one arrives, naming the sender and the thread;
 * clicking it opens that thread. No card for the thread already on screen.
 */
export function ChatStreamWatcher() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [cards, setCards] = useState<Incoming[]>([]);
  const enabled = Boolean(user?.employee) && canGrant(user, "hr.employees", "view", "own");

  useEffect(() => {
    if (!enabled) return;
    return connectChatStream();
  }, [enabled]);

  useEffect(
    () =>
      onChatEvent((event) => {
        if (event.type !== "chat.message") return;
        qc.invalidateQueries({ queryKey: ["chat", "unread"] });
        const viewing =
          location.pathname === "/chat" &&
          new URLSearchParams(location.search).get("thread") === event.thread_id;
        if (viewing) return;
        setCards((list) => [...list.filter((c) => c.thread_id !== event.thread_id), event]);
        setTimeout(
          () => setCards((list) => list.filter((c) => c.message_id !== event.message_id)),
          SHOWN_MS,
        );
      }),
    [qc, location.pathname, location.search],
  );

  if (cards.length === 0) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
      {cards.map((c) => (
        <button
          key={c.message_id}
          type="button"
          role="status"
          onClick={() => {
            setCards((list) => list.filter((x) => x.message_id !== c.message_id));
            navigate(`/chat?thread=${c.thread_id}`);
          }}
          className="flex items-start gap-3 rounded-card border border-border border-l-4 border-l-accent bg-surface p-3 text-left shadow-card hover:bg-surface-subtle"
        >
          <Avatar name={c.sender_name} url={c.sender_avatar_url} seed={c.sender_employee_id} />
          <span className="min-w-0 flex-1">
            <span className="block text-label font-semibold text-text-primary">
              {c.sender_name}
              <span className="font-normal text-text-muted">
                {" · "}
                {c.thread_name ?? "Direct message"}
              </span>
            </span>
            <span className="block truncate text-caption text-text-secondary">
              {c.mentioned.length > 0 ? "Mentioned you: " : ""}
              {c.preview}
            </span>
          </span>
        </button>
      ))}
    </div>
  );
}
