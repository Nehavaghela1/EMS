import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { NotificationsPage } from "../pages/NotificationsPage";
import * as platformApi from "../../platform/api";
import type { NotificationEvent } from "../../platform/api";
import * as AuthContextModule from "../../../app/auth-context";

const EVENTS: NotificationEvent[] = [
  {
    key: "leave_rejected",
    module: "Time and leave",
    label: "Leave rejected",
    has_in_app: true,
    has_email: true,
    email_template: "leave.decision",
    switches: [{ recipient: "employee", in_app: true, email: true }],
  },
  {
    key: "employee_goals_updated",
    module: "Performance",
    label: "Goals changed by someone else",
    has_in_app: true,
    has_email: false,
    email_template: null,
    switches: [
      { recipient: "employee", in_app: true, email: false },
      { recipient: "manager", in_app: true, email: false },
    ],
  },
];

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/settings/notifications"]}>
      <NotificationsPage />
    </MemoryRouter>,
  );
}

describe("Package 5.3: NotificationsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    // The owner: every grant (UI-01 gates each control on its permission).
    vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
      status: "authenticated",
      user: { id: "u1", email: "o@acme.test", role: "owner", company_id: "c1", is_active: true, must_change_password: false, employee: null, permissions: [] } as AuthContextModule.CurrentUser,
      login: vi.fn(),
      establishSession: vi.fn(),
      logout: vi.fn(),
      sessionExpired: false,
    });
  });

  it("groups events by module with a tick per recipient and channel", async () => {
    vi.spyOn(platformApi, "listNotificationEvents").mockResolvedValue(EVENTS);
    renderPage();
    const leave = await screen.findByRole("region", { name: "Time and leave" });
    expect(within(leave).getByLabelText("Leave rejected — Employee email")).toBeChecked();
    expect(within(leave).getByRole("link", { name: "Edit template" })).toHaveAttribute(
      "href",
      "/settings/templates?key=leave.decision",
    );
    const perf = screen.getByRole("region", { name: "Performance" });
    expect(within(perf).queryByLabelText(/email/)).toBeNull();
    expect(within(perf).getByLabelText("Goals changed by someone else — Manager in app")).toBeChecked();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("saves only the switches that changed", async () => {
    vi.spyOn(platformApi, "listNotificationEvents").mockResolvedValue(EVENTS);
    const save = vi.spyOn(platformApi, "saveNotificationSwitches").mockResolvedValue(EVENTS);
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByLabelText("Goals changed by someone else — Manager in app"));
    await user.click(screen.getByLabelText("Leave rejected — Employee email"));
    await user.click(screen.getByLabelText("Leave rejected — Employee email"));
    await user.click(screen.getByRole("button", { name: "Save 1 change" }));
    expect(save).toHaveBeenCalledWith([
      { event: "employee_goals_updated", recipient: "manager", in_app: false, email: false },
    ]);
    expect(await screen.findByRole("status")).toHaveTextContent("Notifications saved.");
  });
});
