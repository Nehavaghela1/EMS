import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  Drawer,
  EmptyState,
  FormRow,
  PageHeader,
  PageShell,
  Select,
} from "../../../shared/ui";
import {
  createChatThread,
  listChatMessages,
  listChatThreads,
  sendChatMessage,
} from "../api";
import { listEmployees } from "../../hr/api";
import { useCan } from "../../../app/useCan";

export function ChatPage() {
  const qc = useQueryClient();
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [composer, setComposer] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [selectedEmpId, setSelectedEmpId] = useState("");
  const [groupName, setGroupName] = useState("");
  // Every /chat route is hr.employees view own. Picking a colleague also lists
  // GET /employees, which is hr.employees view team.
  const canChat = useCan("hr.employees", "view", "own");
  const canListColleagues = useCan("hr.employees", "view", "team");
  const canStartChat = canChat && canListColleagues;

  const threadsQuery = useQuery({
    queryKey: ["chat", "threads"],
    queryFn: listChatThreads,
    enabled: canChat,
    refetchInterval: 15000,
  });

  const messagesQuery = useQuery({
    queryKey: ["chat", "messages", activeThreadId],
    queryFn: () => listChatMessages(activeThreadId!),
    enabled: canChat && Boolean(activeThreadId),
    refetchInterval: activeThreadId ? 4000 : false,
  });

  const employeesQuery = useQuery({
    queryKey: ["employees", "chat-directory"],
    queryFn: () => listEmployees({ page: 1, limit: 100 }),
    enabled: canStartChat,
  });

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && activeThreadId && !newOpen) {
        setActiveThreadId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeThreadId, newOpen]);

  const sendMut = useMutation({
    mutationFn: () => sendChatMessage(activeThreadId!, composer.trim()),
    onSuccess: () => {
      setComposer("");
      qc.invalidateQueries({ queryKey: ["chat", "messages", activeThreadId] });
      qc.invalidateQueries({ queryKey: ["chat", "threads"] });
      qc.invalidateQueries({ queryKey: ["chat", "unread"] });
    },
  });

  const createMut = useMutation({
    mutationFn: () =>
      createChatThread({
        kind: groupName.trim() ? "group" : "direct",
        name: groupName.trim() || null,
        member_employee_ids: [selectedEmpId],
      }),
    onSuccess: (thread) => {
      qc.invalidateQueries({ queryKey: ["chat", "threads"] });
      setNewOpen(false);
      setSelectedEmpId("");
      setGroupName("");
      setActiveThreadId(thread.id);
    },
  });

  const threads = threadsQuery.data ?? [];
  const messages = messagesQuery.data ?? [];
  const employees = employeesQuery.data?.items ?? [];

  return (
    <PageShell>
      <PageHeader
        title="Chat"
        description="Direct and group text messaging with your team."
        actions={
          canStartChat ? (
            <Button variant="primary" onClick={() => setNewOpen(true)}>
              New Chat
            </Button>
          ) : undefined
        }
      />

      {canChat && (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card>
          <div className="flex flex-col gap-2">
            {threads.length === 0 ? (
              <EmptyState title="No conversations" description="Start a chat with a colleague." />
            ) : (
              threads.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveThreadId(t.id)}
                  className={`text-left p-3 rounded-md border transition-colors ${
                    activeThreadId === t.id
                      ? "border-primary bg-primary-subtle"
                      : "border-border bg-surface hover:bg-surface-muted"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-sm text-text-primary">
                      {t.name || (t.kind === "direct" ? "Direct Message" : "Group Chat")}
                    </span>
                    {t.unread_count > 0 && (
                      <span className="px-2 py-0.5 text-xs font-bold rounded-full bg-primary text-white">
                        {t.unread_count}
                      </span>
                    )}
                  </div>
                  {t.last_message_preview && (
                    <div className="text-xs text-text-secondary truncate mt-1">
                      {t.last_message_preview}
                    </div>
                  )}
                </button>
              ))
            )}
          </div>
        </Card>

        <div className="md:col-span-2">
          <Card>
            {!activeThreadId ? (
              <EmptyState
                title="Select a conversation"
                description="Choose a thread from the list or start a new chat."
              />
            ) : (
              <div className="flex flex-col gap-4">
                <div className="flex flex-col gap-2 max-h-96 overflow-y-auto">
                  {messages.length === 0 ? (
                    <EmptyState title="No messages yet" description="Say hello to start the thread." />
                  ) : (
                    messages.map((m) => (
                      <div key={m.id} className="p-2.5 rounded-md bg-surface-muted border border-border">
                        <div className="flex items-center justify-between text-xs text-text-secondary mb-1">
                          <span className="font-semibold text-text-primary">
                            {m.sender_name || "Colleague"}
                          </span>
                          <span>{new Date(m.created_at).toLocaleTimeString()}</span>
                        </div>
                        <div className={`text-sm ${m.is_deleted ? "italic text-text-secondary" : "text-text-primary"}`}>
                          {m.body}
                        </div>
                      </div>
                    ))
                  )}
                </div>

                <div className="flex gap-2">
                  <textarea
                    rows={2}
                    placeholder="Type a message... (Enter to send, Shift+Enter for newline)"
                    value={composer}
                    onChange={(e) => setComposer(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        if (composer.trim()) sendMut.mutate();
                      }
                    }}
                    className="flex-1 rounded-md border border-border bg-surface px-3 py-2 text-body text-text-primary"
                  />
                  <Button
                    variant="primary"
                    onClick={() => sendMut.mutate()}
                    disabled={!composer.trim() || sendMut.isPending}
                  >
                    Send
                  </Button>
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
      )}

      {canStartChat && (
      <Drawer open={newOpen} onClose={() => setNewOpen(false)} title="Start a Chat">
        <div className="flex flex-col gap-3">
          <FormRow label="Colleague" required>
            <Select value={selectedEmpId} onChange={(e) => setSelectedEmpId(e.target.value)}>
              <option value="">Select colleague...</option>
              {employees.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.employee_code} — {e.first_name} {e.last_name}
                </option>
              ))}
            </Select>
          </FormRow>
          <FormRow label="Group Name (optional)">
            <input
              type="text"
              value={groupName}
              onChange={(e) => setGroupName(e.target.value)}
              placeholder="Leave blank for direct message"
              className="w-full rounded-md border border-border bg-surface px-3 py-2 text-body"
            />
          </FormRow>
          <Button
            variant="primary"
            onClick={() => createMut.mutate()}
            disabled={!selectedEmpId || createMut.isPending}
          >
            Start Conversation
          </Button>
        </div>
      </Drawer>
      )}
    </PageShell>
  );
}
