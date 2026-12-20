import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { ChatPage } from "../pages/ChatPage";
import { ChatStreamWatcher } from "../components/ChatStreamWatcher";
import * as api from "../api";
import * as stream from "../stream";
import * as AuthContextModule from "../../../app/auth-context";

/** Package 7 chat screen. Only the network layer (and the stream connection) is mocked. */

const ME = "e-me";
const ANA = { employee_id: "e-ana", name: "Ana Shah", avatar_url: "/avatars/ana.png" };
const MINE = { employee_id: ME, name: "Neel Rao", avatar_url: null };

function signIn() {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "neel@acme.test",
      role: "employee",
      company_id: "c",
      employee: { id: ME, employee_code: "E1", first_name: "Neel", last_name: "Rao", department_id: null, position: null },
      grants: { "hr.employees": { level: "view", scope: "own", mode: "default" } },
    } as unknown as AuthContextModule.CurrentUser,
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  });
}

const THREAD: api.ChatThreadItem = {
  id: "t1",
  kind: "direct",
  name: null,
  last_message_at: "2026-12-18T10:05:00Z",
  created_at: "2026-12-01T00:00:00Z",
  unread_count: 2,
  last_message_preview: "See you",
  member_employee_ids: [ME, ANA.employee_id],
  members: [MINE, ANA],
  last_read_message_id: "m1",
  last_read_at: "2026-12-18T10:00:00Z",
};

function msg(over: Partial<api.ChatMessageItem>): api.ChatMessageItem {
  return {
    id: "m",
    thread_id: "t1",
    sender_employee_id: ANA.employee_id,
    sender_name: ANA.name,
    sender_avatar_url: ANA.avatar_url,
    body: "hi",
    is_deleted: false,
    created_at: "2026-12-18T10:00:00Z",
    edited_at: null,
    attachments: [],
    mention_employee_ids: [],
    ...over,
  };
}

const MESSAGES = [
  msg({ id: "m1", body: "Morning", created_at: "2026-12-18T10:00:00Z" }),
  msg({ id: "m2", body: "Are you in?", created_at: "2026-12-18T10:01:00Z" }),
  msg({ id: "m3", body: "See you", created_at: "2026-12-18T10:02:00Z" }),
  msg({
    id: "m4",
    sender_employee_id: ME,
    sender_name: MINE.name,
    sender_avatar_url: null,
    body: "On my way",
    created_at: "2026-12-18T10:05:00Z",
    edited_at: "2026-12-18T10:06:00Z",
  }),
];

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{loc.pathname + loc.search}</p>;
}

function renderAt(path: string, node: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="*" element={<>{node}<Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  signIn();
  vi.spyOn(api, "listChatThreads").mockResolvedValue([THREAD]);
  vi.spyOn(api, "listChatMessages").mockResolvedValue(MESSAGES);
  vi.spyOn(api, "getAttachmentLink").mockResolvedValue("/api/v1/files/download/f?expires=1&signature=s");
  vi.spyOn(api, "markChatRead").mockResolvedValue(0);
  vi.spyOn(api, "getChatSettings").mockResolvedValue({ theme: "plain" });
  vi.spyOn(api, "sendTyping").mockResolvedValue();
  vi.spyOn(stream, "connectChatStream").mockReturnValue(() => undefined);
});

describe("chat page", () => {
  it("lists conversations with unread counts and the colleague's profile photo", async () => {
    renderAt("/chat", <ChatPage />);
    const list = await screen.findByRole("complementary", { name: "Conversations" });
    expect(await within(list).findByText("Ana Shah")).toBeInTheDocument();
    expect(within(list).getByLabelText("2 unread")).toHaveTextContent("2");
    expect(within(list).getByRole("img", { name: "Ana Shah" })).toHaveAttribute("src", ANA.avatar_url);
  });

  it("opens a thread with a date separator, the unread marker, grouping and (edited)", async () => {
    renderAt("/chat?thread=t1", <ChatPage />);
    const list = await screen.findByRole("list", { name: "Messages" });
    // One day separator (the label depends on today, so only its place is checked).
    const seps = within(list).getAllByRole("separator");
    expect(seps[0]).not.toHaveAccessibleName("New messages");
    expect(list.firstElementChild).toBe(seps[0]);
    const marker = within(list).getByRole("separator", { name: "New messages" });
    // The marker sits right before the first message after the read point (m2).
    const items = Array.from(list.children);
    const next = items[items.indexOf(marker) + 1] as HTMLElement;
    expect(next).toHaveAttribute("data-message-id", "m2");
    // m1 starts a run (name shown); m3 continues m2's run, so the name is not repeated.
    expect(within(list).getAllByText("Ana Shah")).toHaveLength(2);
    expect(within(list).getByText("(edited)")).toBeInTheDocument();
  });

  it("offers thread members after @ and sends the mention", async () => {
    const send = vi.spyOn(api, "sendChatMessage").mockResolvedValue(MESSAGES[0]);
    const user = userEvent.setup();
    renderAt("/chat?thread=t1", <ChatPage />);
    const box = await screen.findByLabelText("Message");
    await user.type(box, "ping @An");
    const picker = await screen.findByRole("listbox", { name: "Mention someone" });
    await user.click(within(picker).getByRole("button", { name: /Ana Shah/ }));
    await user.type(box, "please look{Enter}");
    await waitFor(() =>
      expect(send).toHaveBeenCalledWith("t1", {
        body: "ping @Ana Shah please look",
        mention_employee_ids: [ANA.employee_id],
        files: [],
      }),
    );
  });

  it("sends an attached file", async () => {
    const send = vi.spyOn(api, "sendChatMessage").mockResolvedValue(MESSAGES[0]);
    const user = userEvent.setup();
    renderAt("/chat?thread=t1", <ChatPage />);
    const file = new File(["x"], "plan.pdf", { type: "application/pdf" });
    await user.upload(await screen.findByTestId("chat-file-input"), file);
    expect(screen.getByRole("list", { name: "Files to send" })).toHaveTextContent("plan.pdf");
    await user.type(screen.getByLabelText("Message"), "the plan");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() =>
      expect(send).toHaveBeenCalledWith("t1", { body: "the plan", mention_employee_ids: [], files: [file] }),
    );
  });

  it("edits only your own messages", async () => {
    const edit = vi.spyOn(api, "editChatMessage").mockResolvedValue(MESSAGES[3]);
    const user = userEvent.setup();
    renderAt("/chat?thread=t1", <ChatPage />);
    const list = await screen.findByRole("list", { name: "Messages" });
    const mine = list.querySelector('[data-message-id="m4"]') as HTMLElement;
    const theirs = list.querySelector('[data-message-id="m1"]') as HTMLElement;
    expect(within(theirs).queryByRole("button", { name: "Edit message" })).not.toBeInTheDocument();
    await user.click(within(mine).getByRole("button", { name: "Edit message" }));
    const area = within(mine).getByRole("textbox", { name: "Edit message" });
    await user.clear(area);
    await user.type(area, "Running late");
    await user.click(within(mine).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(edit).toHaveBeenCalledWith("t1", "m4", "Running late"));
  });

  it("starts a chat with a colleague the server offers", async () => {
    const people = vi.spyOn(api, "listChatPeople").mockResolvedValue([ANA]);
    const create = vi.spyOn(api, "createChatThread").mockResolvedValue({ ...THREAD, id: "t9" });
    const user = userEvent.setup();
    renderAt("/chat", <ChatPage />);
    await user.click(await screen.findByRole("button", { name: "New chat" }));
    const found = await screen.findByRole("list", { name: "Colleagues" });
    await user.click(within(found).getByRole("button", { name: /Ana Shah/ }));
    expect(people).toHaveBeenCalled();
    await waitFor(() =>
      expect(create).toHaveBeenCalledWith({ kind: "direct", member_employee_ids: [ANA.employee_id] }),
    );
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/chat?thread=t9"));
  });

  it("shows who is typing from the stream", async () => {
    renderAt("/chat?thread=t1", <ChatPage />);
    await screen.findByRole("list", { name: "Messages" });
    act(() => stream.emitChatEvent({ type: "chat.typing", thread_id: "t1", name: "Ana Shah" }));
    expect(await screen.findByText("Ana Shah is typing…")).toBeInTheDocument();
  });
});

describe("new message popup", () => {
  const EVENT: stream.ChatEvent = {
    type: "chat.message",
    thread_id: "t1",
    thread_name: null,
    message_id: "m9",
    sender_employee_id: ANA.employee_id,
    sender_name: "Ana Shah",
    sender_avatar_url: ANA.avatar_url,
    preview: "Lunch?",
    mentioned: [],
  };

  it("names the sender and the thread, and opens it on click", async () => {
    const user = userEvent.setup();
    renderAt("/dashboard", <ChatStreamWatcher />);
    act(() => stream.emitChatEvent(EVENT));
    const card = await screen.findByRole("status");
    expect(card).toHaveTextContent("Ana Shah");
    expect(card).toHaveTextContent("Direct message");
    expect(card).toHaveTextContent("Lunch?");
    await user.click(card);
    expect(screen.getByTestId("where")).toHaveTextContent("/chat?thread=t1");
  });

  it("stays quiet for the thread already on screen", async () => {
    renderAt("/chat?thread=t1", <ChatStreamWatcher />);
    act(() => stream.emitChatEvent(EVENT));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });
});

describe("stream parsing", () => {
  it("splits frames, skips heartbeats and keeps the unfinished rest", () => {
    const text =
      'retry: 3000\n\n: ping\n\nevent: chat.typing\ndata: {"type":"chat.typing","thread_id":"t1","name":"A"}\n\nevent: chat.mess';
    const { events, rest } = stream.parseSse(text);
    expect(events).toEqual([{ type: "chat.typing", thread_id: "t1", name: "A" }]);
    expect(rest).toBe("event: chat.mess");
  });
});
