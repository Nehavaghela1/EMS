import { API_BASE_URL, apiClient, getAccessToken } from "../../app/api-client";

/**
 * The chat event stream (server-sent events, GET /chat/stream). One connection per tab,
 * opened by ChatStreamWatcher in the app shell; pages subscribe with `onChatEvent`.
 *
 * `fetch` rather than `EventSource`: EventSource cannot send the Authorization header,
 * and the access token must not go into a URL. The server closes each stream after about
 * a minute and the client reconnects at once; after a failure it waits longer each time.
 * While the stream is down the status is "down" and pages may poll as a fallback.
 */

export type ChatEvent =
  | {
      type: "chat.message";
      thread_id: string;
      thread_name: string | null;
      message_id: string;
      sender_employee_id: string;
      sender_name: string;
      sender_avatar_url: string | null;
      preview: string;
      mentioned: string[];
    }
  | { type: "chat.typing"; thread_id: string; name: string }
  | { type: "chat.edited" | "chat.deleted"; thread_id: string; message_id: string };

export type StreamStatus = "connecting" | "open" | "down";

type Listener = (event: ChatEvent) => void;
type StatusListener = (status: StreamStatus) => void;

const listeners = new Set<Listener>();
const statusListeners = new Set<StatusListener>();
let status: StreamStatus = "connecting";

export function onChatEvent(fn: Listener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function onStreamStatus(fn: StatusListener): () => void {
  statusListeners.add(fn);
  fn(status);
  return () => statusListeners.delete(fn);
}

export function streamStatus(): StreamStatus {
  return status;
}

function setStatus(next: StreamStatus) {
  if (next === status) return;
  status = next;
  statusListeners.forEach((fn) => fn(next));
}

/** Exposed for tests: hand one parsed event to every subscriber. */
export function emitChatEvent(event: ChatEvent) {
  listeners.forEach((fn) => fn(event));
}

/** Split an SSE text buffer into complete events; returns them and the unfinished rest. */
export function parseSse(buffer: string): { events: ChatEvent[]; rest: string } {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events: ChatEvent[] = [];
  for (const block of blocks) {
    const data = block
      .split("\n")
      .filter((l) => l.startsWith("data:"))
      .map((l) => l.slice(5).trimStart())
      .join("\n");
    if (!data) continue;
    try {
      events.push(JSON.parse(data) as ChatEvent);
    } catch {
      // A malformed frame is skipped, never fatal.
    }
  }
  return { events, rest };
}

function streamUrl(): string {
  return `${API_BASE_URL.replace(/\/$/, "")}/chat/stream`;
}

const RETRY_MS = 3000;
const MAX_BACKOFF_MS = 30_000;

/** Open the stream and keep it open until the returned function is called. */
export function connectChatStream(): () => void {
  const controller = new AbortController();
  let failures = 0;

  const wait = (ms: number) =>
    new Promise<void>((resolve) => {
      const t = setTimeout(resolve, ms);
      controller.signal.addEventListener("abort", () => {
        clearTimeout(t);
        resolve();
      });
    });

  async function once(): Promise<void> {
    const res = await fetch(streamUrl(), {
      headers: { Authorization: `Bearer ${getAccessToken() ?? ""}`, Accept: "text/event-stream" },
      credentials: "include",
      signal: controller.signal,
    });
    if (res.status === 401) {
      // Let the api client refresh the access token, then try again.
      await apiClient.get("/chat/unread-count").catch(() => undefined);
      throw new Error("unauthorised");
    }
    if (!res.ok || !res.body) throw new Error(`stream ${res.status}`);
    setStatus("open");
    failures = 0;
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSse(buffer);
      buffer = parsed.rest;
      parsed.events.forEach(emitChatEvent);
    }
  }

  (async () => {
    while (!controller.signal.aborted) {
      try {
        await once();
        await wait(0);
      } catch {
        if (controller.signal.aborted) break;
        failures += 1;
        setStatus("down");
        await wait(Math.min(RETRY_MS * 2 ** (failures - 1), MAX_BACKOFF_MS));
      }
    }
  })();

  return () => controller.abort();
}
