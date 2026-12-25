import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../../../app/auth-context";
import { useCan } from "../../../app/useCan";
import { parseApiError } from "../../../shared/api/errors";
import { ConfirmDialog } from "../../../shared/components/ConfirmDialog";
import {
  addGroupMembers,
  createChatThread,
  deleteChatMessage,
  editChatMessage,
  leaveGroup,
  listChatMessages,
  listChatThreads,
  markChatRead,
  removeGroupMember,
  sendChatMessage,
  sendTyping,
  type ChatMessageItem,
  type ChatPerson,
} from "../api";
import { onChatEvent, onStreamStatus, type StreamStatus } from "../stream";
import { Avatar } from "../components/Avatar";
import { Composer, type Outgoing } from "../components/Composer";
import { MemberPanel } from "../components/MemberPanel";
import { reopenDock } from "../components/ChatDock";
import { MessageList } from "../components/MessageList";
import { ThreadList, threadFace, threadTitle } from "../components/ThreadList";
import { chatThemeStyle, useChatTheme } from "../themes";
import type { ChatThemeId } from "../api";

const FALLBACK_POLL_MS = 15_000;
const TYPING_SHOWN_MS = 4000;

/**
 * Chat (package 7). Three columns: conversations, the conversation, its members. New
 * messages, edits and typing arrive on the server-sent event stream; the page polls only
 * while that stream is down. Every signed-in person has chat (hr.employees view own);
 * whom they can reach is the server's decision.
 */
export function ChatPage() {
  const qc = useQueryClient();
  const { user } = useAuth();
  const canChat = useCan("hr.employees", "view", "own");
  const myId = user?.employee?.id ?? null;
  const [params, setParams] = useSearchParams();
  const activeId = params.get("thread");
  const [error, setError] = useState<string | null>(null);
  const [stream, setStream] = useState<StreamStatus>("connecting");
  const [typing, setTyping] = useState<Record<string, number>>({});
  // The read point when the thread was opened, for the "New messages" marker.
  const [openedAt, setOpenedAt] = useState<{ id: string; from: string | null } | null>(null);
  const opened = useRef<string | null>(null);

  useEffect(() => onStreamStatus(setStream), []);
  useEffect(() => reopenDock(), []);
  const poll = stream === "down" ? FALLBACK_POLL_MS : false;

  const threads = useQuery({
    queryKey: ["chat", "threads"],
    queryFn: listChatThreads,
    enabled: canChat,
    refetchInterval: poll,
  });
  const messages = useQuery({
    queryKey: ["chat", "messages", activeId],
    queryFn: () => listChatMessages(activeId!),
    enabled: canChat && Boolean(activeId),
    refetchInterval: poll,
  });
  const active = threads.data?.find((t) => t.id === activeId) ?? null;

  // Remember the read point once per opened thread, before reading it moves.
  useEffect(() => {
    if (!active || opened.current === active.id) return;
    opened.current = active.id;
    setOpenedAt({ id: active.id, from: active.last_read_at });
  }, [active]);

  // Opening a thread reads it; the list's counts then refresh.
  useEffect(() => {
    if (messages.isSuccess) {
      qc.invalidateQueries({ queryKey: ["chat", "threads"] });
      qc.invalidateQueries({ queryKey: ["chat", "unread"] });
    }
  }, [messages.isSuccess, messages.dataUpdatedAt, qc]);

  useEffect(
    () =>
      onChatEvent((event) => {
        qc.invalidateQueries({ queryKey: ["chat", "threads"] });
        if (event.type === "chat.typing") {
          setTyping((t) => ({ ...t, [`${event.thread_id}:${event.name}`]: Date.now() }));
          return;
        }
        if (event.thread_id === activeId) {
          qc.invalidateQueries({ queryKey: ["chat", "messages", activeId] });
          if (event.type === "chat.message") void markChatRead(event.thread_id, event.message_id);
        }
      }),
    [qc, activeId],
  );

  useEffect(() => {
    const t = setInterval(() => {
      const now = Date.now();
      setTyping((all) =>
        Object.fromEntries(Object.entries(all).filter(([, at]) => now - at < TYPING_SHOWN_MS)),
      );
    }, 1000);
    return () => clearInterval(t);
  }, []);

  const onError = (err: unknown) => setError(parseApiError(err).message);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["chat", "messages", activeId] });
    qc.invalidateQueries({ queryKey: ["chat", "threads"] });
  };

  const send = useMutation({
    mutationFn: (out: Outgoing) => sendChatMessage(activeId!, out),
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError,
  });
  const start = useMutation({
    mutationFn: (p: ChatPerson) =>
      createChatThread({ kind: "direct", member_employee_ids: [p.employee_id] }),
    onSuccess: (t) => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["chat", "threads"] });
      setParams({ thread: t.id });
    },
    onError,
  });

  const [confirmLeave, setConfirmLeave] = useState(false);
  const [theme, setTheme, themeError, themeChoices] = useChatTheme();
  const startGroup = useMutation({
    mutationFn: ({ name, ids }: { name: string; ids: string[] }) =>
      createChatThread({ kind: "group", name, member_employee_ids: ids }),
    onSuccess: (t) => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["chat", "threads"] });
      setParams({ thread: t.id });
    },
    onError,
  });
  const afterMembers = () => {
    setError(null);
    qc.invalidateQueries({ queryKey: ["chat", "threads"] });
  };
  const addPeople = async (ids: string[]) => {
    if (!activeId) return;
    try {
      await addGroupMembers(activeId, ids);
      afterMembers();
    } catch (err) {
      onError(err);
    }
  };
  const removePerson = async (employeeId: string) => {
    if (!activeId) return;
    try {
      await removeGroupMember(activeId, employeeId);
      afterMembers();
    } catch (err) {
      onError(err);
    }
  };
  const leave = async () => {
    setConfirmLeave(false);
    if (!activeId) return;
    try {
      await leaveGroup(activeId);
      afterMembers();
      setParams({});
    } catch (err) {
      onError(err);
    }
  };

  const members = active?.members ?? [];
  const others = members.filter((m) => m.employee_id !== myId);
  const typingHere = Object.keys(typing)
    .filter((k) => k.startsWith(`${activeId}:`))
    .map((k) => k.slice((activeId ?? "").length + 1));

  if (!canChat) return null;

  return (
    <div className="flex h-full min-h-0 bg-bg">
      <ThreadList
        threads={threads.data ?? []}
        myId={myId}
        activeId={activeId}
        onOpen={(id) => setParams({ thread: id })}
        onStart={(p) => start.mutate(p)}
        onStartGroup={(name, ids) => startGroup.mutate({ name, ids })}
      />
      <section
        aria-label="Conversation"
        data-chat-theme={theme.id}
        style={chatThemeStyle(theme)}
        className="flex min-w-0 flex-1 flex-col"
      >
        {(error ?? themeError) && (
          <p role="alert" className="m-0 border-b border-danger bg-danger-bg px-4 py-2 text-label text-danger">
            {error ?? themeError}
          </p>
        )}
        {active ? (
          <>
            <header className="flex items-center gap-3 border-b border-border bg-surface px-4 py-3">
              <Avatar
                name={threadTitle(active, myId)}
                url={threadFace(active, myId)?.avatar_url ?? null}
                seed={threadFace(active, myId)?.employee_id ?? active.id}
              />
              <div className="min-w-0">
                <h2 className="m-0 truncate text-section font-semibold text-text-primary">
                  {threadTitle(active, myId)}
                </h2>
                <p className="m-0 text-caption text-text-muted">
                  {active.kind === "group" ? `${members.length} members` : "Direct message"}
                  {stream === "down" && " · reconnecting…"}
                </p>
              </div>
              <label className="ml-auto flex items-center gap-2 text-caption text-text-secondary">
                Theme
                <select
                  aria-label="Chat theme"
                  value={theme.id}
                  onChange={(e) => setTheme(e.target.value as ChatThemeId)}
                  className="rounded-control border border-border bg-surface px-1.5 py-0.5 text-caption"
                >
                  {themeChoices.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </select>
              </label>
            </header>
            <MessageList
              messages={messages.data ?? []}
              myId={myId}
              members={members}
              unreadFrom={openedAt?.id === active.id ? openedAt.from : undefined}
              typing={typingHere}
              onEdit={(m: ChatMessageItem, body: string) =>
                editChatMessage(active.id, m.id, body).then(refresh, onError)
              }
              onDelete={(m: ChatMessageItem) => {
                deleteChatMessage(active.id, m.id).then(refresh, onError);
              }}
            />
            <Composer
              members={others}
              sending={send.isPending}
              onSend={(out) => send.mutateAsync(out)}
              onTyping={() => void sendTyping(active.id).catch(() => undefined)}
            />
          </>
        ) : (
          <div className="flex flex-1 flex-col items-center justify-center gap-2 text-text-muted">
            <span aria-hidden="true" className="text-page-title">💬</span>
            <p className="m-0 text-body">Pick a conversation, or start one with New chat.</p>
          </div>
        )}
      </section>
      {active && (
        <MemberPanel
          thread={active}
          myId={myId}
          onAdd={(ids) => void addPeople(ids)}
          onRemove={(id) => void removePerson(id)}
          onLeave={() => setConfirmLeave(true)}
        />
      )}
      <ConfirmDialog
        open={confirmLeave}
        title="Leave group"
        message="Leave this group? You will stop getting its messages."
        confirmLabel="Leave"
        danger
        onConfirm={() => void leave()}
        onCancel={() => setConfirmLeave(false)}
      />
    </div>
  );
}
