import { apiClient } from "../../app/api-client";

export interface ChatThreadItem {
  id: string;
  kind: "direct" | "group";
  name: string | null;
  last_message_at: string | null;
  created_at: string;
  unread_count: number;
  last_message_preview: string | null;
  member_employee_ids: string[];
}

export interface ChatMessageItem {
  id: string;
  thread_id: string;
  sender_employee_id: string;
  sender_name: string | null;
  body: string;
  is_deleted: boolean;
  created_at: string;
  edited_at: string | null;
}

export async function listChatThreads(): Promise<ChatThreadItem[]> {
  const { data } = await apiClient.get<ChatThreadItem[]>("/api/v1/chat/threads");
  return data;
}

export async function getChatUnreadCount(): Promise<number> {
  const { data } = await apiClient.get<{ unread_count: number }>("/api/v1/chat/unread-count");
  return data.unread_count;
}

export async function createChatThread(payload: {
  kind: "direct" | "group";
  name?: string | null;
  member_employee_ids: string[];
}): Promise<ChatThreadItem> {
  const { data } = await apiClient.post<ChatThreadItem>("/api/v1/chat/threads", payload);
  return data;
}

export async function listChatMessages(threadId: string): Promise<ChatMessageItem[]> {
  const { data } = await apiClient.get<ChatMessageItem[]>(
    `/api/v1/chat/threads/${threadId}/messages`
  );
  return data;
}

export async function sendChatMessage(
  threadId: string,
  body: string
): Promise<ChatMessageItem> {
  const { data } = await apiClient.post<ChatMessageItem>(
    `/api/v1/chat/threads/${threadId}/messages`,
    { body }
  );
  return data;
}
