import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { parseApiError } from "../../../shared/api/errors";
import {
  deleteChatMessage,
  editChatMessage,
  listChatMessages,
  listChatThreads,
  sendChatMessage,
  type ChatThreadItem,
} from "../api";
import { onChatEvent } from "../stream";
import { Avatar } from "./Avatar";
import { Composer, type Outgoing } from "./Composer";
import { MessageList } from "./MessageList";
import { threadFace, threadTitle } from "./ThreadList";
import { chatThemeStyle, useChatTheme } from "../themes";

export type DockState = "bar" | "open" | "closed";
const STATE_KEY = "ems.chat.dock";

function savedState(): DockState {
  try {
    const v = sessionStorage.getItem(STATE_KEY);
    return v === "open" || v === "closed" ? v : "bar";
  } catch {
    return "bar";
  }
}

/** Opening the full chat page brings a closed dock back as a bar. */
export function reopenDock(): void {
  try {
    if (sessionStorage.getItem(STATE_KEY) === "closed") sessionStorage.setItem(STATE_KEY, "bar");
  } catch {
    /* private mode */
  }
}

/** The dock's size per state, so the shell can keep the page clear of it. */
export const DOCK_SPACE: Record<DockState, { right: string; bottom: string }> = {
  closed: { right: "0", bottom: "0" },
  bar: { right: "0", bottom: "3.25rem" },
  open: { right: "23rem", bottom: "0" },
};

/**
 * 9A G1: chat docked bottom-right on every page. Collapsed it is a bar with the unread
 * count; opened it grows upward into the person's conversations and one conversation.
 * It is position: fixed, so it never moves when the page scrolls, and the shell pads
 * the page by DOCK_SPACE so it covers nothing behind it. Closing hides it until the
 * person next opens the full chat page (the rail's Chat item).
 */
export function ChatDock({
  myId,
  onState,
}: {
  myId: string | null;
  onState?: (s: DockState) => void;
}) {
  const qc = useQueryClient();
  const [state, setState] = useState<DockState>(savedState);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [theme] = useChatTheme();

  useEffect(() => {
    onState?.(state);
    try {
      sessionStorage.setItem(STATE_KEY, state);
    } catch {
      /* private mode */
    }
  }, [state, onState]);

  const threads = useQuery({ queryKey: ["chat", "threads"], queryFn: listChatThreads, enabled: state !== "closed" });
  const messages = useQuery({
    queryKey: ["chat", "messages", threadId],
    queryFn: () => listChatMessages(threadId!),
    enabled: state === "open" && Boolean(threadId),
  });
  useEffect(() => {
    if (messages.isSuccess) qc.invalidateQueries({ queryKey: ["chat", "threads"] });
  }, [messages.isSuccess, messages.dataUpdatedAt, qc]);
  useEffect(
    () =>
      onChatEvent((event) => {
        qc.invalidateQueries({ queryKey: ["chat", "threads"] });
        if (event.thread_id === threadId) qc.invalidateQueries({ queryKey: ["chat", "messages", threadId] });
      }),
    [qc, threadId],
  );

  const onError = (err: unknown) => setError(parseApiError(err).message);
  const refresh = () => {
    setError(null);
    qc.invalidateQueries({ queryKey: ["chat", "messages", threadId] });
    qc.invalidateQueries({ queryKey: ["chat", "threads"] });
  };
  const send = useMutation({
    mutationFn: (out: Outgoing) => sendChatMessage(threadId!, out),
    onSuccess: refresh,
    onError,
  });

  if (state === "closed") return null;

  const list: ChatThreadItem[] = threads.data ?? [];
  const unread = list.reduce((n, t) => n + t.unread_count, 0);
  const active = list.find((t) => t.id === threadId) ?? null;
  const members = active?.members ?? [];

  return (
    <section
      aria-label="Chat dock"
      data-dock={state}
      style={{ position: "fixed", right: "1rem", bottom: 0, zIndex: 40, ...chatThemeStyle(theme) }}
      className="flex w-[22rem] flex-col overflow-hidden rounded-t-card border border-b-0 border-border bg-surface shadow-card"
    >
      <header className="flex items-center gap-2 bg-surface px-3 py-2">
        <button
          type="button"
          aria-expanded={state === "open"}
          onClick={() => setState((s) => (s === "open" ? "bar" : "open"))}
          className="flex min-w-0 flex-1 items-center gap-2 text-left text-label font-semibold text-text-primary"
        >
          {active && state === "open" ? threadTitle(active, myId) : "Chat"}
          {unread > 0 && (
            <span
              aria-label={`${unread} unread`}
              className="min-w-5 rounded-full bg-danger px-1.5 text-center text-caption font-semibold text-white"
            >
              {unread}
            </span>
          )}
        </button>
        {state === "open" && active && (
          <button
            type="button"
            onClick={() => setThreadId(null)}
            className="rounded-control px-1.5 text-caption text-text-secondary hover:bg-surface-subtle"
          >
            All chats
          </button>
        )}
        <button
          type="button"
          aria-label={state === "open" ? "Minimise chat" : "Expand chat"}
          onClick={() => setState((s) => (s === "open" ? "bar" : "open"))}
          className="rounded-control px-1.5 text-text-secondary hover:bg-surface-subtle"
        >
          {state === "open" ? "▾" : "▴"}
        </button>
        <button
          type="button"
          aria-label="Close chat"
          onClick={() => setState("closed")}
          className="rounded-control px-1.5 text-text-secondary hover:bg-surface-subtle"
        >
          ✕
        </button>
      </header>
      {state === "open" && (
        <div data-chat-surface className="flex h-[28rem] flex-col border-t border-border">
          {error && (
            <p role="alert" className="m-0 bg-danger-bg px-3 py-1 text-caption text-danger">
              {error}
            </p>
          )}
          {active ? (
            <>
              <MessageList
                messages={messages.data ?? []}
                myId={myId}
                members={members}
                unreadFrom={undefined}
                typing={[]}
                onEdit={(m, body) => editChatMessage(active.id, m.id, body).then(refresh, onError)}
                onDelete={(m) => {
                  deleteChatMessage(active.id, m.id).then(refresh, onError);
                }}
              />
              <Composer
                members={members.filter((m) => m.employee_id !== myId)}
                sending={send.isPending}
                onSend={(out) => send.mutateAsync(out)}
              />
            </>
          ) : (
            <ul aria-label="Chats" className="m-0 flex-1 list-none overflow-y-auto p-1">
              {list.map((t) => {
                const face = threadFace(t, myId);
                const title = threadTitle(t, myId);
                return (
                  <li key={t.id}>
                    <button
                      type="button"
                      onClick={() => setThreadId(t.id)}
                      className="flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left hover:bg-surface-subtle"
                    >
                      <Avatar name={title} url={face?.avatar_url ?? null} seed={face?.employee_id ?? t.id} size="sm" />
                      <span className="min-w-0 flex-1 truncate text-body">{title}</span>
                      {t.unread_count > 0 && (
                        <span className="rounded-full bg-danger px-1.5 text-caption font-semibold text-white">
                          {t.unread_count}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
              {threads.isSuccess && list.length === 0 && (
                <li className="px-3 py-6 text-center text-caption text-text-muted">No conversations yet.</li>
              )}
              <li className="px-2 py-2">
                <Link to="/chat" className="text-caption text-accent">
                  Open full chat
                </Link>
              </li>
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
