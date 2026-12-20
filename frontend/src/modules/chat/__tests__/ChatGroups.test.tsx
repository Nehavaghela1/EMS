import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChatPage } from "../pages/ChatPage";
import * as api from "../api";
import * as stream from "../stream";
import * as AuthContextModule from "../../../app/auth-context";

/** 9A G2 group chats: create, manage members, leave. Only the network layer is mocked. */

const ME = "e-me";
const ANA = { employee_id: "e-ana", name: "Ana Shah", avatar_url: null };
const RAVI = { employee_id: "e-ravi", name: "Ravi Iyer", avatar_url: null };
const MINE = { employee_id: ME, name: "Neel Rao", avatar_url: null };

function group(createdBy: string): api.ChatThreadItem {
  return {
    id: "g1",
    kind: "group",
    name: "Launch crew",
    last_message_at: null,
    created_at: "2026-12-01T00:00:00Z",
    unread_count: 0,
    last_message_preview: null,
    member_employee_ids: [ME, ANA.employee_id],
    members: [MINE, ANA],
    last_read_message_id: null,
    last_read_at: null,
    created_by: createdBy,
  };
}

function renderPage(path = "/chat?thread=g1") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <ChatPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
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
  vi.spyOn(api, "listChatMessages").mockResolvedValue([]);
  vi.spyOn(api, "markChatRead").mockResolvedValue(0);
  vi.spyOn(api, "getChatSettings").mockResolvedValue({ theme: "plain" });
  vi.spyOn(api, "sendTyping").mockResolvedValue();
  vi.spyOn(api, "listChatPeople").mockResolvedValue([ANA, RAVI]);
  vi.spyOn(stream, "connectChatStream").mockReturnValue(() => undefined);
});

describe("group chats", () => {
  it("creates a named group with the people picked", async () => {
    vi.spyOn(api, "listChatThreads").mockResolvedValue([]);
    const create = vi.spyOn(api, "createChatThread").mockResolvedValue(group(ME));
    const user = userEvent.setup();
    renderPage("/chat");
    await user.click(await screen.findByRole("button", { name: "New group" }));
    const form = screen.getByRole("form", { name: "New group" });
    const submit = within(form).getByRole("button", { name: /Create group/ });
    expect(submit).toBeDisabled();
    await user.type(within(form).getByLabelText("Group name"), "  Launch crew ");
    await user.click(await within(form).findByRole("checkbox", { name: "Ana Shah" }));
    await user.click(within(form).getByRole("checkbox", { name: "Ravi Iyer" }));
    await user.click(within(form).getByRole("button", { name: "Create group (2)" }));
    expect(create).toHaveBeenCalledWith({
      kind: "group",
      name: "Launch crew",
      member_employee_ids: [ANA.employee_id, RAVI.employee_id],
    });
  });

  it("the group's manager adds and removes people", async () => {
    vi.spyOn(api, "listChatThreads").mockResolvedValue([group(ME)]);
    const add = vi.spyOn(api, "addGroupMembers").mockResolvedValue(group(ME));
    const remove = vi.spyOn(api, "removeGroupMember").mockResolvedValue(group(ME));
    const user = userEvent.setup();
    renderPage();
    const panel = await screen.findByRole("complementary", { name: "Members" });
    expect(within(panel).queryByRole("button", { name: "Remove Neel Rao" })).not.toBeInTheDocument();
    await user.click(await within(panel).findByRole("button", { name: "Remove Ana Shah" }));
    expect(remove).toHaveBeenCalledWith("g1", ANA.employee_id);

    await user.click(within(panel).getByRole("button", { name: "Add people" }));
    const offer = within(panel).getByRole("list", { name: "People to add" });
    // Ana is already in the group, so only Ravi is offered.
    await user.click(await within(offer).findByRole("button", { name: /Ravi Iyer/ }));
    expect(within(offer).queryByRole("button", { name: /Ana Shah/ })).not.toBeInTheDocument();
    expect(add).toHaveBeenCalledWith("g1", [RAVI.employee_id]);
  });

  it("a member who does not manage the group can only leave, after confirming", async () => {
    vi.spyOn(api, "listChatThreads").mockResolvedValue([group(ANA.employee_id)]);
    const leave = vi.spyOn(api, "leaveGroup").mockResolvedValue();
    const user = userEvent.setup();
    renderPage();
    const panel = await screen.findByRole("complementary", { name: "Members" });
    await within(panel).findByText("Ana Shah");
    expect(within(panel).queryByRole("button", { name: "Add people" })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /^Remove/ })).not.toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Leave group" }));
    expect(leave).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(leave).toHaveBeenCalledWith("g1"));
  });
});
