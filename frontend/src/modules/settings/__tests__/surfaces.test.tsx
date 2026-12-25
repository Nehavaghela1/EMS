import type { ComponentType } from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BOX_ICONS } from "../engine/boxes";
import { SETTINGS_SURFACES, boxesForSurface, surfaceForBox, type SettingsSurface } from "../engine/surfaces";
import * as engineApi from "../engine/api";
import type { SettingBox } from "../engine/api";
import { MySettingsPage } from "../pages/MySettingsPage";
import { TeamSettingsPage } from "../pages/TeamSettingsPage";
import { HrSettingsPage } from "../pages/HrSettingsPage";
import { AdminSettingsPage } from "../pages/AdminSettingsPage";
import { AccessGuard } from "../../../shared/components/AccessGuard";
import { ROUTE_ACCESS, canOpen } from "../../../app/routeAccess";
import * as AuthContextModule from "../../../app/auth-context";
import { defaultGrants } from "../../../test-utils/defaultGrants";

describe("settings surfaces (S39, S40)", () => {
  it("assigns every box in BOX_ICONS to exactly one surface (S40)", () => {
    const seen = new Map<string, string>();
    for (const surface of SETTINGS_SURFACES) {
      for (const box of surface.boxes) {
        expect(seen.has(box), `Duplicate box ${box} on ${surface.id} and ${seen.get(box)}`).toBe(
          false,
        );
        seen.set(box, surface.id);
      }
    }
    for (const boxId of Object.keys(BOX_ICONS)) {
      expect(seen.has(boxId), `Box ${boxId} is not assigned to any surface`).toBe(true);
    }
    expect(seen.size).toBe(Object.keys(BOX_ICONS).length);
  });

  it("filters boxes per surface cleanly", () => {
    const allBoxes = Object.keys(BOX_ICONS).map((id) => ({ id }));
    const hrBoxes = boxesForSurface("hr", allBoxes);
    expect(hrBoxes.some((b) => b.id === "payroll")).toBe(true);
    expect(hrBoxes.some((b) => b.id === "organization")).toBe(false);
    expect(surfaceForBox("organization")).toBe("admin");
    expect(surfaceForBox("approvals")).toBe("manager");
  });
});

/* ---------- the four screens (package 18 catch-up) ---------- */

function signIn(role: AuthContextModule.UserRole, grants = defaultGrants(role)) {
  vi.spyOn(AuthContextModule, "useAuth").mockReturnValue({
    status: "authenticated",
    user: {
      id: "u1",
      email: "me@acme.test",
      role,
      grants,
      company_id: "c1",
      is_active: true,
      must_change_password: false,
      employee: null,
      permissions: [],
    },
    login: vi.fn(),
    establishSession: vi.fn(),
    logout: vi.fn(),
    sessionExpired: false,
  } as unknown as ReturnType<typeof AuthContextModule.useAuth>);
}

/** Every box the catalogue knows, as the server would return them to the owner. */
const ALL_BOXES: SettingBox[] = Object.keys(BOX_ICONS).map((id) => ({
  id,
  name: `Box ${id}`,
  description: `About ${id}`,
  pages: [{ id: "main", name: "Main", setting_count: 1 }],
  setting_count: 1,
  changed_count: 0,
}));

const SCREENS: { surface: SettingsSurface; path: "/settings/my" | "/settings/team" | "/settings/hr" | "/settings/admin"; Page: ComponentType; label: string }[] = [
  { surface: "employee", path: "/settings/my", Page: MySettingsPage, label: "My Settings" },
  { surface: "manager", path: "/settings/team", Page: TeamSettingsPage, label: "Team Settings" },
  { surface: "hr", path: "/settings/hr", Page: HrSettingsPage, label: "HR Settings" },
  { surface: "admin", path: "/settings/admin", Page: AdminSettingsPage, label: "Admin Settings" },
];

function openGuarded(path: (typeof SCREENS)[number]["path"], Page: ComponentType) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AccessGuard rule={ROUTE_ACCESS[path]}>
          <Page />
        </AccessGuard>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const boxLinks = (region: HTMLElement) =>
  within(region)
    .getAllByRole("link")
    .map((a) => a.getAttribute("href") ?? "")
    .filter((h) => h.startsWith("/settings/box/"))
    .map((h) => h.replace("/settings/box/", ""));

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(engineApi, "getEngineSettings").mockResolvedValue({ settings: [], boxes: ALL_BOXES });
});

describe.each(SCREENS)("$label screen ($path)", ({ surface, path, Page, label }) => {
  it("renders its own label and only the boxes it owns", async () => {
    signIn("owner");
    openGuarded(path, Page);
    expect(screen.getByRole("heading", { name: label })).toBeInTheDocument();
    const region = await screen.findByRole("region", { name: `${label} boxes` });
    const owned = SETTINGS_SURFACES.find((s) => s.id === surface)!.boxes;
    expect(boxLinks(region).sort()).toEqual([...owned].sort());
    for (const other of SETTINGS_SURFACES.filter((s) => s.id !== surface)) {
      for (const box of other.boxes) expect(boxLinks(region)).not.toContain(box);
    }
  });

  it("shows a designed error with a retry when the boxes cannot load", async () => {
    signIn("owner");
    vi.spyOn(engineApi, "getEngineSettings").mockRejectedValue(new Error("down"));
    openGuarded(path, Page);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(`${label} could not be loaded.`);
    expect(within(alert).getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("who may reach each surface", () => {
  it("an employee reaches only My Settings; typing another surface's address shows no access", async () => {
    signIn("employee");
    expect(SCREENS.map((s) => canOpen(AuthContextModule.useAuth().user, s.path))).toEqual([true, false, false, false]);
    for (const { path, Page, label } of SCREENS.slice(1)) {
      const { unmount } = openGuarded(path, Page);
      expect(screen.queryByRole("heading", { name: label })).not.toBeInTheDocument();
      expect(screen.getByRole("alert")).toBeInTheDocument();
      unmount();
    }
  });

  it("a manager reaches My and Team Settings, not HR or Admin", () => {
    signIn("manager");
    const user = AuthContextModule.useAuth().user;
    expect(SCREENS.map((s) => canOpen(user, s.path))).toEqual([true, true, false, false]);
  });

  it("HR reaches My, Team and HR Settings; the owner reaches all four", () => {
    signIn("hr_admin");
    expect(SCREENS.map((s) => canOpen(AuthContextModule.useAuth().user, s.path)).slice(0, 3)).toEqual([true, true, true]);
    signIn("owner");
    expect(SCREENS.map((s) => canOpen(AuthContextModule.useAuth().user, s.path))).toEqual([true, true, true, true]);
  });

  it("a person with no notifications grant cannot reach My Settings", () => {
    signIn("employee", {});
    openGuarded("/settings/my", MySettingsPage);
    expect(screen.queryByRole("heading", { name: "My Settings" })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("a box tile shows its setting count and how many were changed", async () => {
    signIn("owner");
    vi.spyOn(engineApi, "getEngineSettings").mockResolvedValue({
      settings: [],
      boxes: [
        { ...ALL_BOXES.find((b) => b.id === "payroll")!, setting_count: 4, changed_count: 2 },
        { ...ALL_BOXES.find((b) => b.id === "people")!, setting_count: 1, changed_count: 0 },
      ],
    });
    openGuarded("/settings/hr", HrSettingsPage);
    const region = await screen.findByRole("region", { name: "HR Settings boxes" });
    const [payroll, people] = within(region).getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("/settings/box/"));
    expect(people).toHaveAttribute("href", "/settings/box/people");
    expect(within(payroll).getByText("2 changed")).toBeInTheDocument();
    expect(within(payroll).getByText("4 settings")).toBeInTheDocument();
    expect(within(people).queryByText(/changed/)).not.toBeInTheDocument();
  });

  it("a surface whose boxes are all hidden says so instead of drawing an empty grid", async () => {
    signIn("owner");
    vi.spyOn(engineApi, "getEngineSettings").mockResolvedValue({ settings: [], boxes: [] });
    openGuarded("/settings/hr", HrSettingsPage);
    expect(await screen.findByText("Nothing to configure here yet")).toBeInTheDocument();
  });
});
