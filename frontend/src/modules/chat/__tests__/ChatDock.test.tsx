import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChatDock, DOCK_SPACE, type DockState } from "../components/ChatDock";
import { ChatPage } from "../pages/ChatPage";
import * as api from "../api";
import * as stream from "../stream";
import * as AuthContextModule from "../../../app/auth-context";

/** 9A G1 docked chat and G5 per-person themes. Only the network layer is mocked. */

const ME = "e-me";
const ANA = { employee_id: "e-ana", name: "Ana Shah", avatar_url: null };
const MINE = { employee_id: ME, name: "Neel Rao", avatar_url: null };

const THREAD: api.ChatThreadItem = {
  id: "t1",
  kind: "direct",
  name: null,
  last_message_at: "2026-12-18T10:05:00Z",
  created_at: "2026-12-01T00:00:00Z",
  unread_count: 3,
  last_message_preview: "See you",
  member_employee_ids: [ME, ANA.employee_id],
  members: [MINE, ANA],
  last_read_message_id: null,
  last_read_at: null,
};

function wrap(node: React.ReactNode, path = "/home") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  vi.spyOn(api, "listChatThreads").mockResolvedValue([THREAD]);
  vi.spyOn(api, "listChatMessages").mockResolvedValue([]);
  vi.spyOn(api, "markChatRead").mockResolvedValue(0);
  vi.spyOn(api, "sendTyping").mockResolvedValue();
  vi.spyOn(api, "getChatSettings").mockResolvedValue({ theme: "plain" });
  vi.spyOn(stream, "connectChatStream").mockReturnValue(() => undefined);
});

describe("chat dock", () => {
  it("starts as a fixed bottom-right bar with the unread count and grows upward when opened", async () => {
    const states: DockState[] = [];
    const user = userEvent.setup();
    wrap(<ChatDock myId={ME} onState={(s) => states.push(s)} />);
    const dock = screen.getByRole("region", { name: "Chat dock" });
    expect(dock.style.position).toBe("fixed");
    expect(dock.style.right).toBe("1rem");
    expect(["0", "0px"]).toContain(dock.style.bottom);
    expect(dock).toHaveAttribute("data-dock", "bar");
    expect(await within(dock).findByLabelText("3 unread")).toHaveTextContent("3");
    expect(within(dock).queryByRole("list", { name: "Chats" })).not.toBeInTheDocument();

    await user.click(within(dock).getByRole("button", { name: "Expand chat" }));
    expect(dock).toHaveAttribute("data-dock", "open");
    await user.click(await within(dock).findByRole("button", { name: /Ana Shah/ }));
    expect(within(dock).getByRole("textbox", { name: "Message" })).toBeInTheDocument();
    expect(states).toEqual(["bar", "open"]);
  });

  it("closes, and the full chat page brings it back", async () => {
    const user = userEvent.setup();
    const first = wrap(<ChatDock myId={ME} />);
    await user.click(screen.getByRole("button", { name: "Close chat" }));
    expect(screen.queryByRole("region", { name: "Chat dock" })).not.toBeInTheDocument();
    first.unmount();

    // Still closed on the next page.
    const second = wrap(<ChatDock myId={ME} />);
    expect(screen.queryByRole("region", { name: "Chat dock" })).not.toBeInTheDocument();
    second.unmount();

    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u1",
        role: "employee",
        company_id: "c",
        employee: { id: ME },
        grants: { "hr.employees": { level: "view", scope: "own", mode: "default" } },
      } as unknown as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    const page = wrap(<ChatPage />, "/chat");
    await screen.findByRole("complementary", { name: "Conversations" });
    page.unmount();
    wrap(<ChatDock myId={ME} />);
    expect(screen.getByRole("region", { name: "Chat dock" })).toHaveAttribute("data-dock", "bar");
  });

  it("reserves its space so the page behind is not covered", () => {
    expect(DOCK_SPACE.closed).toEqual({ right: "0", bottom: "0" });
    expect(DOCK_SPACE.bar.bottom).not.toBe("0");
    expect(DOCK_SPACE.open.right).not.toBe("0");
  });
});

describe("chat themes", () => {
  it("shows the person's saved theme and saves a new choice", async () => {
    vi.spyOn(api, "getChatSettings").mockResolvedValue({ theme: "dusk" });
    const save = vi.spyOn(api, "updateChatSettings").mockResolvedValue({ theme: "mint" });
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: {
        id: "u1",
        role: "employee",
        company_id: "c",
        employee: { id: ME },
        grants: { "hr.employees": { level: "view", scope: "own", mode: "default" } },
      } as unknown as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
    const user = userEvent.setup();
    wrap(<ChatPage />, "/chat?thread=t1");
    const select = await screen.findByRole("combobox", { name: "Chat theme" });
    const convo = screen.getByRole("region", { name: "Conversation" });
    await waitFor(() => expect(select).toHaveValue("dusk"));
    expect(convo).toHaveAttribute("data-chat-theme", "dusk");
    expect(convo.style.getPropertyValue("--color-accent")).toBe("#7a4fc9");

    await user.selectOptions(select, "mint");
    expect(save).toHaveBeenCalledWith("mint", expect.anything());
    await waitFor(() => expect(convo).toHaveAttribute("data-chat-theme", "mint"));
    // Only supplied options are offered.
    expect(within(select).getAllByRole("option").map((o) => o.getAttribute("value"))).toEqual([
      "plain",
      "mist",
      "dusk",
      "mint",
      "dots",
      "grid",
    ]);
  });
});
