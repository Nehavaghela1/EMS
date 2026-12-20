import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { Component, isValidElement, type ReactElement, type ReactNode } from "react";
import { render, waitFor, cleanup } from "@testing-library/react";
import { MemoryRouter, createRoutesFromChildren, type RouteObject } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { apiClient } from "../api-client";
import { ToastProvider } from "../toast-context";
import { TimerProvider } from "../timer-context";
import type { CurrentUser } from "../auth-context";
import { AppRouter } from "../router";
import { ROUTE_ACCESS } from "../routeAccess";
import { NAV_SECTIONS } from "../AppLayout";
import { SETTINGS_NAV } from "../../modules/settings/layout/settingsNav";
import { DEFAULT_GRANTS } from "../../test-utils/defaultGrants";

/**
 * Package UI-02 Job A (Rule A2): when the navbar or the Settings sub-navbar already
 * names where the user is, the page must not repeat that name as a heading.
 *
 * Driven by the real tables, so a page added later is checked without editing this
 * file: every address the sidebar (NAV_SECTIONS) or the Settings menu (SETTINGS_NAV)
 * links to, that the router opens through ROUTE_ACCESS, is rendered as the router
 * renders it inside the shell (Settings pages inside SettingsLayout), and no <h1> on
 * it may read the same as a nav label that leads there.
 */

let mockUser: CurrentUser | null = null;

vi.mock("../auth-context", () => ({
  useAuth: () => ({
    user: mockUser,
    status: "authenticated",
    logout: vi.fn(),
    establishSession: vi.fn(),
    refreshUser: vi.fn(),
  }),
}));

function owner(): CurrentUser {
  return {
    id: "usr-owner",
    email: "owner@example.com",
    role: "owner",
    company_id: "cmp-1",
    is_active: true,
    must_change_password: false,
    employee: { id: "emp-1", first_name: "Olive", last_name: "Owner" },
    permissions: [],
    grants: DEFAULT_GRANTS.owner,
  } as unknown as CurrentUser;
}

/** Every request succeeds empty: the page renders its empty state. */
function emptyAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const data = Object.assign([], { items: [], total: 0, page: 1, page_size: 20, documents: [] });
  return Promise.resolve({ status: 200, statusText: "OK", data, headers: {}, config } as AxiosResponse);
}

/** Every request fails: the page renders its error state. A page whose loaded state
 * needs a richer reply than the empty stub still draws its header around the error. */
function failingAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const response = { status: 500, statusText: "Error", data: { detail: "stub" }, headers: {}, config } as AxiosResponse;
  return Promise.reject(Object.assign(new Error("stub"), { isAxiosError: true, config, response }));
}

const ADAPTERS = [emptyAdapter, failingAdapter];

class Boundary extends Component<{ onError: (e: Error) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error) {
    this.props.onError(error);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** Every nav label that leads to an address: the item itself, the sidebar section it
 * sits under, and for Settings pages the Settings group and "Settings" itself. */
function navLabels(): Map<string, Set<string>> {
  const labels = new Map<string, Set<string>>();
  const add = (to: string, ...names: string[]) => {
    const set = labels.get(to) ?? new Set<string>();
    for (const n of names) set.add(n.trim().toLowerCase());
    labels.set(to, set);
  };
  const settingsSection = NAV_SECTIONS.find((s) => s.id === "settings")?.label ?? "Settings";
  for (const section of NAV_SECTIONS) {
    if (section.to) add(section.to, section.label);
    for (const child of section.children ?? []) add(child.to, child.label, section.label);
  }
  for (const group of SETTINGS_NAV) {
    for (const item of group.items) add(item.to, item.label, group.title, settingsSection);
  }
  return labels;
}

type Props = { path?: string; children?: ReactNode };

function flatten(routes: RouteObject[]): RouteObject[] {
  return routes.flatMap((r) => [r, ...flatten(r.children ?? [])]);
}

/** The page each address renders inside <Protected>, as the router registers it. */
function pageFor(path: string): ReactNode | undefined {
  const tree = AppRouter() as ReactElement<Props>;
  const route = flatten(createRoutesFromChildren(tree.props.children)).find((r) => r.path === path);
  const el = route?.element;
  return isValidElement(el) ? (el.props as Props).children : undefined;
}

const LABELS = navLabels();
const PATHS = [...LABELS.keys()].filter((p) => p in ROUTE_ACCESS && !p.includes(":")).sort();

const originalAdapter = apiClient.defaults.adapter;

beforeEach(() => {
  mockUser = owner();
  apiClient.defaults.adapter = emptyAdapter;
});

afterEach(() => {
  cleanup();
  apiClient.defaults.adapter = originalAdapter;
});

describe("no page header repeats the nav (Rule A2)", () => {
  it("walks the real nav (sanity: many linked pages, the confirmed ones among them)", () => {
    expect(PATHS.length).toBeGreaterThan(40);
    for (const p of ["/settings/account", "/leaves", "/attendance", "/org-chart", "/settings/employee-fields", "/payroll/raises"]) {
      expect(PATHS).toContain(p);
    }
  });

  it.each(PATHS)("%s draws no <h1> that repeats its nav label", async (path) => {
    const page = pageFor(path);
    expect(page, `${path} is linked from the nav but the router has no page for it`).toBeDefined();
    const labels = LABELS.get(path) ?? new Set<string>();
    const repeats: string[] = [];
    const crashes: string[] = [];
    let rendered = 0;
    // Each page is drawn with every request empty, then with every request failing. A
    // drawing that crashes on the stub is not checked; at least one must draw cleanly,
    // so no page passes by rendering nothing.
    for (const adapter of ADAPTERS) {
      apiClient.defaults.adapter = adapter;
      const errors: Error[] = [];
      const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      const { container, unmount } = render(
        <QueryClientProvider client={qc}>
          <MemoryRouter initialEntries={[path]}>
            <ToastProvider>
              <TimerProvider>
                <Boundary onError={(e) => errors.push(e)}>{page}</Boundary>
              </TimerProvider>
            </ToastProvider>
          </MemoryRouter>
        </QueryClientProvider>,
      );
      await waitFor(() => expect(qc.isFetching()).toBe(0));
      await new Promise((r) => setTimeout(r, 20));
      if (errors.length > 0 || container.innerHTML === "") {
        crashes.push(`${adapter.name}: ${errors.map((e) => e.message).join("; ")}`);
      } else {
        rendered++;
        for (const h of Array.from(container.querySelectorAll("h1"))) {
          const text = (h.textContent ?? "").trim();
          if (labels.has(text.toLowerCase())) repeats.push(`${adapter.name}: ${text}`);
        }
      }
      unmount();
    }

    expect(rendered, `${path} never drew cleanly: ${crashes.join(" | ")}`).toBeGreaterThan(0);
    expect(repeats).toEqual([]);
  });
});
