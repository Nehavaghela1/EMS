import { apiClient } from "../../app/api-client";

/** Someone the signed-in person may chat with. The avatar is their employee profile photo. */
export interface ChatPerson {
  employee_id: string;
  name: string;
  avatar_url: string | null;
}

export interface ChatAttachment {
  id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  /** The chat link route; it answers with a short-lived signed download URL. */
  file_url: string;
}

export interface ChatThreadItem {
  id: string;
  kind: "direct" | "group";
  name: string | null;
  last_message_at: string | null;
  created_at: string;
  unread_count: number;
  last_message_preview: string | null;
  member_employee_ids: string[];
  members: ChatPerson[];
  last_read_message_id: string | null;
  last_read_at: string | null;
  /** 9A G2: who manages a group's members (its creator, or whoever took over). */
  created_by?: string | null;
}

export interface ChatMessageItem {
  id: string;
  thread_id: string;
  sender_employee_id: string;
  sender_name: string | null;
  sender_avatar_url: string | null;
  body: string;
  is_deleted: boolean;
  created_at: string;
  edited_at: string | null;
  attachments: ChatAttachment[];
  mention_employee_ids: string[];
}

export async function listChatThreads(): Promise<ChatThreadItem[]> {
  const { data } = await apiClient.get<ChatThreadItem[]>("/chat/threads");
  return data;
}

export async function getChatUnreadCount(): Promise<number> {
  const { data } = await apiClient.get<{ unread_count: number }>("/chat/unread-count");
  return data.unread_count;
}

export async function listChatPeople(q?: string): Promise<ChatPerson[]> {
  const { data } = await apiClient.get<ChatPerson[]>("/chat/people", {
    params: q ? { q } : undefined,
  });
  return data;
}

export async function createChatThread(payload: {
  kind: "direct" | "group";
  name?: string | null;
  member_employee_ids: string[];
}): Promise<ChatThreadItem> {
  const { data } = await apiClient.post<ChatThreadItem>("/chat/threads", payload);
  return data;
}

/** 9A G2: the group's manager adds people. */
export async function addGroupMembers(threadId: string, employeeIds: string[]): Promise<ChatThreadItem> {
  const { data } = await apiClient.post<ChatThreadItem>(`/chat/threads/${threadId}/members`, {
    member_employee_ids: employeeIds,
  });
  return data;
}

/** 9A G2: the group's manager removes someone. */
export async function removeGroupMember(threadId: string, employeeId: string): Promise<ChatThreadItem> {
  const { data } = await apiClient.delete<ChatThreadItem>(
    `/chat/threads/${threadId}/members/${employeeId}`,
  );
  return data;
}

/** 9A G2: leave a group. */
export async function leaveGroup(threadId: string): Promise<void> {
  await apiClient.post(`/chat/threads/${threadId}/leave`);
}

export async function listChatMessages(threadId: string): Promise<ChatMessageItem[]> {
  const { data } = await apiClient.get<ChatMessageItem[]>(`/chat/threads/${threadId}/messages`);
  return data;
}

export async function sendChatMessage(
  threadId: string,
  payload: { body: string; mention_employee_ids?: string[]; files?: File[] },
): Promise<ChatMessageItem> {
  const files = payload.files ?? [];
  if (files.length === 0) {
    const { data } = await apiClient.post<ChatMessageItem>(`/chat/threads/${threadId}/messages`, {
      body: payload.body,
      mention_employee_ids: payload.mention_employee_ids ?? [],
    });
    return data;
  }
  const form = new FormData();
  form.append("body", payload.body);
  for (const id of payload.mention_employee_ids ?? []) form.append("mention_employee_ids", id);
  for (const f of files) form.append("files", f);
  const { data } = await apiClient.post<ChatMessageItem>(
    `/chat/threads/${threadId}/messages/upload`,
    form,
  );
  return data;
}

export async function editChatMessage(
  threadId: string,
  messageId: string,
  body: string,
): Promise<ChatMessageItem> {
  const { data } = await apiClient.put<ChatMessageItem>(
    `/chat/threads/${threadId}/messages/${messageId}`,
    { body },
  );
  return data;
}

export async function deleteChatMessage(
  threadId: string,
  messageId: string,
): Promise<ChatMessageItem> {
  const { data } = await apiClient.delete<ChatMessageItem>(
    `/chat/threads/${threadId}/messages/${messageId}`,
  );
  return data;
}

export async function markChatRead(threadId: string, messageId?: string): Promise<number> {
  const { data } = await apiClient.post<{ unread_count: number }>(`/chat/threads/${threadId}/read`, {
    message_id: messageId ?? null,
  });
  return data.unread_count;
}

export async function sendTyping(threadId: string): Promise<void> {
  await apiClient.post(`/chat/threads/${threadId}/typing`);
}

/** `file_url` is relative to the API base (e.g. /chat/attachments/{id}/link). */
export async function getAttachmentLink(fileUrl: string): Promise<string> {
  const { data } = await apiClient.get<{ url: string }>(fileUrl);
  return data.url;
}

/** 9A G5: the signed-in person's chat theme, one of the supplied set. */
export type ChatThemeId = "plain" | "mist" | "dusk" | "mint" | "dots" | "grid";

export interface ChatSettings {
  theme: ChatThemeId;
  /** Package 23: the backgrounds the company offers; plain is always one. */
  available_themes?: ChatThemeId[];
}

export async function getChatSettings(): Promise<ChatSettings> {
  const { data } = await apiClient.get<ChatSettings>("/chat/settings");
  return data;
}

export async function updateChatSettings(theme: ChatThemeId): Promise<ChatSettings> {
  const { data } = await apiClient.put<ChatSettings>("/chat/settings", { theme });
  return data;
}
